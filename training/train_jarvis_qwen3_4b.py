"""Google Colab / GPU QLoRA fine-tuning pipeline for JARVIS-Qwen3-4B.

Trains `unsloth/Qwen3-4B-unsloth-bnb-4bit` on a BIG, BIG blended dataset:
  - 10,000+ custom JARVIS conversations (all 99 tools, Notch/VoiceOS/Spotlight,
    dictation cleaning, in-place rewrite, multi-tool chaining, confirmation gate,
    and crisp British JARVIS persona)
  - 15,000+ curated public Hugging Face conversations (general chat, rewriting,
    coding, system-prompt following, and structured function calling)
  = 25,000+ total training conversations!

Features:
  - Qwen3 non-thinking mode (`enable_thinking=False`) for instant iGPU responses
  - Assistant-only loss (`train_on_responses_only`) for cleaner tool calls & voice
  - Auto-tuned for free Google Colab T4 (15 GB VRAM) as well as L4 / A100
  - Automatic GGUF `Q4_K_M` (~2.5 GB) export for LM Studio + optional HF Hub push

Usage (Google Colab / Linux GPU):
  python training/train_jarvis_qwen3_4b.py \\
      --custom-rows 10000 \\
      --public-rows 15000 \\
      --epochs 1 \\
      --hf-user AyanZaman19 \\
      --push
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from typing import Any


BASE_MODEL = "unsloth/Qwen3-4B-unsloth-bnb-4bit"
DEFAULT_JARVIS_SYSTEM = (
    "You are J.A.R.V.I.S, a sharp, loyal, subtly witty British AI desktop assistant "
    "running inside The J.A.R.V.I.S Notch on Windows. Address the user naturally as 'Sir' "
    "when fitting, stay concise and practical, and never fabricate tool outputs."
)


def _clean_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize a ChatML conversation so Qwen3's Jinja template renders cleanly."""
    cleaned: list[dict[str, Any]] = []
    for m in messages:
        role = (m.get("role") or "").strip().lower()
        if role not in ("system", "user", "assistant", "tool"):
            continue
        item: dict[str, Any] = {"role": role}
        content = m.get("content")
        if content is None:
            item["content"] = ""
        elif isinstance(content, str):
            item["content"] = content
        else:
            item["content"] = json.dumps(content, ensure_ascii=False)

        if role == "assistant" and m.get("tool_calls"):
            fixed_calls = []
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        pass
                fixed_calls.append({
                    "id": tc.get("id") or "call_1",
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name") or ""),
                        "arguments": args,
                    },
                })
            item["tool_calls"] = fixed_calls

        if role == "tool":
            if m.get("tool_call_id"):
                item["tool_call_id"] = str(m["tool_call_id"])
            if m.get("name"):
                item["name"] = str(m["name"])

        cleaned.append(item)
    return cleaned


def load_custom_jarvis_rows(custom_jsonl: Path, target_rows: int, seed: int) -> list[dict[str, Any]]:
    """Generate (if needed) and load custom JARVIS JSONL rows."""
    if not custom_jsonl.exists() or sum(1 for _ in open(custom_jsonl, encoding="utf-8")) < target_rows:
        builder = Path(__file__).resolve().parent / "build_jarvis_dataset.py"
        print(f"[Dataset] Generating {target_rows:,} custom JARVIS conversations -> {custom_jsonl}")
        subprocess.run(
            [
                sys.executable,
                str(builder),
                "--out",
                str(custom_jsonl),
                "--target",
                str(target_rows),
                "--seed",
                str(seed),
            ],
            check=True,
        )

    rows: list[dict[str, Any]] = []
    with open(custom_jsonl, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            msgs = _clean_messages(obj.get("messages") or [])
            if len(msgs) >= 2:
                rows.append({"messages": msgs, "source": "jarvis_custom"})
    print(f"[Dataset] Loaded {len(rows):,} custom JARVIS rows.")
    return rows


def _take_smoltalk_subset(config_name: str, limit: int, seed: int) -> list[dict[str, Any]]:
    """Stream and sample a clean subset from HuggingFaceTB/smoltalk."""
    from datasets import load_dataset

    out: list[dict[str, Any]] = []
    try:
        ds = load_dataset("HuggingFaceTB/smoltalk", config_name, split="train", streaming=True)
        ds = ds.shuffle(seed=seed, buffer_size=5000)
        for row in ds:
            msgs = row.get("messages") or []
            if not isinstance(msgs, list) or len(msgs) < 2:
                continue
            # Keep single- to medium-turn conversations so they fit 2048 tokens cleanly
            total_chars = sum(len(str(m.get("content") or "")) for m in msgs)
            if total_chars < 20 or total_chars > 5200:
                continue
            cleaned = _clean_messages(msgs)
            if not cleaned or cleaned[0]["role"] != "system":
                cleaned.insert(0, {"role": "system", "content": DEFAULT_JARVIS_SYSTEM})
            if len(cleaned) >= 3 and cleaned[-1]["role"] == "assistant":
                out.append({"messages": cleaned, "source": f"smoltalk:{config_name}"})
                if len(out) >= limit:
                    break
        print(f"  + smoltalk/{config_name}: {len(out):,} rows")
    except Exception as exc:
        print(f"  ! Skipped smoltalk/{config_name} ({exc})")
    return out


def _take_function_calling_rows(limit: int, seed: int) -> list[dict[str, Any]]:
    """Sample structured tool-calling conversations from public HF datasets."""
    from datasets import load_dataset

    out: list[dict[str, Any]] = []
    # Primary: Salesforce/xlam-function-calling-60k (clean, compact JSON tool calls)
    try:
        ds = load_dataset("Salesforce/xlam-function-calling-60k", split="train", streaming=True)
        ds = ds.shuffle(seed=seed, buffer_size=5000)
        for row in ds:
            query = (row.get("query") or "").strip()
            tools_raw = row.get("tools") or "[]"
            answers_raw = row.get("answers") or "[]"
            if not query or len(query) > 600 or len(str(tools_raw)) > 2400:
                continue
            try:
                answers = json.loads(answers_raw) if isinstance(answers_raw, str) else answers_raw
            except Exception:
                continue
            if not isinstance(answers, list) or not answers:
                continue
            tool_calls = []
            for idx, ans in enumerate(answers[:3], start=1):
                name = str(ans.get("name") or "").strip()
                args = ans.get("arguments") or {}
                if not name:
                    continue
                tool_calls.append({
                    "id": f"call_{idx}",
                    "type": "function",
                    "function": {"name": name, "arguments": args},
                })
            if not tool_calls:
                continue
            sys_prompt = (
                f"{DEFAULT_JARVIS_SYSTEM}\n\n"
                f"Available tools (JSON):\n{tools_raw}"
            )
            msgs = [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": query},
                {"role": "assistant", "content": "", "tool_calls": tool_calls},
            ]
            out.append({"messages": msgs, "source": "xlam_fc"})
            if len(out) >= limit:
                break
        print(f"  + xlam-function-calling-60k: {len(out):,} rows")
    except Exception as exc:
        print(f"  ! Skipped Salesforce/xlam-function-calling-60k ({exc})")

    # Fallback: NousResearch/hermes-function-calling-v1 if xlam was gated/unavailable
    if len(out) < limit // 2:
        try:
            ds = load_dataset("NousResearch/hermes-function-calling-v1", "func_calling_singleturn", split="train", streaming=True)
            ds = ds.shuffle(seed=seed, buffer_size=3000)
            role_map = {"system": "system", "human": "user", "gpt": "assistant", "tool": "tool"}
            for row in ds:
                convs = row.get("conversations") or []
                msgs = []
                for c in convs:
                    r = role_map.get((c.get("from") or "").lower())
                    v = (c.get("value") or "").strip()
                    if r and v:
                        msgs.append({"role": r, "content": v})
                if len(msgs) >= 2 and sum(len(m["content"]) for m in msgs) <= 5200:
                    out.append({"messages": msgs, "source": "hermes_fc"})
                    if len(out) >= limit:
                        break
            print(f"  + hermes-function-calling-v1: total {len(out):,} tool rows")
        except Exception as exc:
            print(f"  ! Skipped hermes-function-calling-v1 ({exc})")

    return out


def load_public_blended_rows(public_rows: int, seed: int) -> list[dict[str, Any]]:
    """Pull a balanced public mix of chat, rewriting, coding, system-prompt, and tool calling."""
    if public_rows <= 0:
        return []
    print(f"[Dataset] Streaming up to {public_rows:,} curated public Hugging Face rows...")
    # Proportions tailored to JARVIS-Qwen3-4B:
    #   25% everyday-conversations (sharp natural chat)
    #   25% self-oss-instruct      (coding & debugging intelligence)
    #   20% smol-rewrite           (VoiceOS rewrite & tone mastery)
    #   15% systemchats-30k        (strict system-prompt adherence)
    #   15% function-calling       (generalized JSON tool calling)
    allocs = [
        ("everyday-conversations", int(public_rows * 0.25)),
        ("self-oss-instruct", int(public_rows * 0.25)),
        ("smol-rewrite", int(public_rows * 0.20)),
        ("systemchats-30k", int(public_rows * 0.15)),
    ]
    rows: list[dict[str, Any]] = []
    for cfg, count in allocs:
        if count > 0:
            rows.extend(_take_smoltalk_subset(cfg, count, seed))
    fc_count = max(0, public_rows - len(rows))
    if fc_count > 0:
        rows.extend(_take_function_calling_rows(fc_count, seed))
    print(f"[Dataset] Loaded {len(rows):,} total public Hugging Face rows.")
    return rows


def format_for_qwen3(tokenizer: Any, messages: list[dict[str, Any]]) -> str:
    """Apply Qwen3 chat template with thinking DISABLED for fast local inference."""
    try:
        text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=False,
            enable_thinking=False,
        )
    except TypeError:
        text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=False,
        )
    # Strip empty Qwen3 think blocks if the template injected them so the model
    # answers immediately without wasting tokens.
    text = text.replace("<|im_start|>assistant\n<think>\n\n</think>\n\n", "<|im_start|>assistant\n")
    return text


def run_sanity_tests(model: Any, tokenizer: Any) -> None:
    """Run quick post-training inference checks right in Colab."""
    from unsloth import FastLanguageModel

    FastLanguageModel.for_inference(model)
    prompts = [
        [
            {"role": "system", "content": DEFAULT_JARVIS_SYSTEM},
            {"role": "user", "content": "Hey JARVIS, who are you and what can you do?"},
        ],
        [
            {"role": "system", "content": DEFAULT_JARVIS_SYSTEM},
            {"role": "user", "content": "open VS Code and play Starboy by The Weeknd"},
        ],
        [
            {
                "role": "system",
                "content": "You are VoiceOS Dictation Cleaner (mode: light). Remove filler words, handle self-corrections, fix punctuation, and return ONLY the cleaned text.",
            },
            {"role": "user", "content": "um hey can we like push the meeting to 3 actually make that 4 30 pm"},
        ],
        [
            {"role": "system", "content": DEFAULT_JARVIS_SYSTEM},
            {"role": "user", "content": "Give me a PowerShell one-liner to check what's using port 18765."},
        ],
    ]

    print("\n================ POST-TRAINING SANITY CHECKS ================")
    for i, msgs in enumerate(prompts, start=1):
        try:
            prompt_text = tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False
            )
        except TypeError:
            prompt_text = tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True
            )
        inputs = tokenizer([prompt_text], return_tensors="pt").to(model.device)
        out = model.generate(
            **inputs,
            max_new_tokens=160,
            temperature=0.35,
            top_p=0.9,
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id,
        )
        reply = tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=False)
        reply = reply.replace("<|im_end|>", "").strip()
        print(f"\n[Test {i}] User: {msgs[-1]['content']}")
        print(f"[Test {i}] JARVIS: {reply}")
    print("=============================================================\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune JARVIS-Qwen3-4B on Google Colab with Unsloth QLoRA.")
    parser.add_argument("--base-model", default=BASE_MODEL)
    parser.add_argument("--custom-jsonl", default="training/jarvis_qwen3_dataset.jsonl")
    parser.add_argument("--custom-rows", type=int, default=10000, help="Unique custom JARVIS rows")
    parser.add_argument("--public-rows", type=int, default=15000, help="Curated public HF rows to blend")
    parser.add_argument("--max-seq-length", type=int, default=2048)
    parser.add_argument("--lora-r", type=int, default=32)
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--max-steps", type=int, default=-1, help="Override epochs if > 0 (e.g., 1500 for faster T4 run)")
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--batch-size", type=int, default=0, help="0 = auto-detect from GPU VRAM")
    parser.add_argument("--grad-accum", type=int, default=0, help="0 = auto-detect from GPU VRAM")
    parser.add_argument("--output-dir", default="outputs/jarvis-qwen3-4b")
    parser.add_argument("--gguf-dir", default="jarvis-qwen3-4b-gguf")
    parser.add_argument("--quant", default="q4_k_m", help="GGUF quant method (q4_k_m, q5_k_m, q8_0)")
    parser.add_argument("--skip-gguf", action="store_true")
    parser.add_argument("--hf-user", default="", help="Hugging Face username (e.g., AyanZaman19)")
    parser.add_argument("--hf-model-repo", default="", help="Override HF GGUF repo (default: <hf-user>/jarvis-qwen3-4b-gguf)")
    parser.add_argument("--hf-dataset-repo", default="", help="Override HF dataset repo (default: <hf-user>/jarvis-qwen3-4b-dataset)")
    parser.add_argument("--push", action="store_true", help="Push merged dataset & GGUF model to Hugging Face Hub")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    import torch
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer
    from unsloth import FastLanguageModel, is_bfloat16_supported
    from unsloth.chat_templates import train_on_responses_only

    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU detected! In Google Colab: Runtime -> Change runtime type -> T4 / L4 / A100 GPU.")

    gpu_name = torch.cuda.get_device_name(0)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    use_bf16 = is_bfloat16_supported()
    print(f"[GPU] {gpu_name} | VRAM: {vram_gb:.1f} GB | Precision: {'bf16' if use_bf16 else 'fp16'}")

    # Auto-tune batch size to keep effective batch = 16 while never OOMing T4 (15 GB)
    batch_size = args.batch_size or (4 if vram_gb >= 22.0 else 2)
    grad_accum = args.grad_accum or max(1, 16 // batch_size)
    print(f"[Train] per_device_batch={batch_size}, grad_accum={grad_accum} (effective batch={batch_size * grad_accum})")

    # 1. Load model & tokenizer in 4-bit QLoRA
    print(f"[Model] Loading {args.base_model} ...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.base_model,
        max_seq_length=args.max_seq_length,
        dtype=None,
        load_in_4bit=True,
    )

    model = FastLanguageModel.get_peft_model(
        model,
        r=args.lora_r,
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
        lora_alpha=args.lora_r,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=args.seed,
        use_rslora=False,
        loftq_config=None,
    )

    # 2. Build + blend the BIG dataset
    custom_rows = load_custom_jarvis_rows(Path(args.custom_jsonl), args.custom_rows, args.seed)
    public_rows = load_public_blended_rows(args.public_rows, args.seed)
    combined = custom_rows + public_rows
    rng = random.Random(args.seed)
    rng.shuffle(combined)
    print(f"[Dataset] TOTAL BLENDED DATASET: {len(combined):,} conversations "
          f"({len(custom_rows):,} JARVIS custom + {len(public_rows):,} public HF)")

    # Save the merged dataset locally (and optionally push to HF Hub)
    merged_path = Path(args.output_dir) / "jarvis_qwen3_merged_dataset.jsonl"
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    with open(merged_path, "w", encoding="utf-8") as f:
        for r in combined:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[Dataset] Saved merged dataset -> {merged_path}")

    # Format into Qwen3 ChatML strings with thinking disabled
    texts = [format_for_qwen3(tokenizer, r["messages"]) for r in combined]
    train_ds = Dataset.from_dict({"text": texts})

    # Optional: Push dataset to HF Hub before training so it's safely backed up
    hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    ds_repo = args.hf_dataset_repo or (f"{args.hf_user}/jarvis-qwen3-4b-dataset" if args.hf_user else "")
    if args.push and ds_repo:
        print(f"[HF] Uploading merged dataset to https://huggingface.co/datasets/{ds_repo} ...")
        try:
            raw_ds = Dataset.from_list([
                {"messages_json": json.dumps(r["messages"], ensure_ascii=False), "source": r["source"]}
                for r in combined
            ])
            raw_ds.push_to_hub(ds_repo, token=hf_token)
            print(f"[HF] Dataset pushed -> {ds_repo}")
        except Exception as exc:
            print(f"[HF] Dataset push warning: {exc}")

    # Free raw Python list before training
    del custom_rows, public_rows, combined, texts
    gc.collect()

    # 3. Configure & run SFTTrainer with assistant-only loss
    sft_kwargs: dict[str, Any] = {
        "output_dir": args.output_dir,
        "dataset_text_field": "text",
        "max_length": args.max_seq_length,
        "per_device_train_batch_size": batch_size,
        "gradient_accumulation_steps": grad_accum,
        "warmup_ratio": 0.05,
        "learning_rate": args.lr,
        "logging_steps": 25,
        "save_strategy": "steps",
        "save_steps": 250,
        "save_total_limit": 2,
        "optim": "adamw_8bit",
        "weight_decay": 0.01,
        "lr_scheduler_type": "cosine",
        "fp16": not use_bf16,
        "bf16": use_bf16,
        "seed": args.seed,
        "report_to": "none",
        "packing": False,
    }
    if args.max_steps > 0:
        sft_kwargs["max_steps"] = args.max_steps
    else:
        sft_kwargs["num_train_epochs"] = args.epochs

    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=train_ds,
        args=SFTConfig(**sft_kwargs),
    )

    trainer = train_on_responses_only(
        trainer,
        instruction_part="<|im_start|>user\n",
        response_part="<|im_start|>assistant\n",
    )

    print("[Train] Starting QLoRA fine-tuning of JARVIS-Qwen3-4B...")
    stats = trainer.train()
    print(f"[Train] Finished! Training runtime: {stats.metrics.get('train_runtime', 0):.1f}s | "
          f"Final loss: {stats.metrics.get('train_loss', 0):.4f}")

    # 4. Save LoRA adapter
    lora_dir = Path(args.output_dir) / "lora_adapter"
    model.save_pretrained(str(lora_dir))
    tokenizer.save_pretrained(str(lora_dir))
    print(f"[Save] Saved LoRA adapter -> {lora_dir}")

    # 5. Live sanity tests
    try:
        run_sanity_tests(model, tokenizer)
    except Exception as exc:
        print(f"[Sanity] Skipped test inference ({exc})")

    # 6. Export quantized GGUF for LM Studio & optionally push to Hugging Face
    if not args.skip_gguf:
        print(f"[GGUF] Exporting {args.quant.upper()} GGUF -> {args.gguf_dir} ...")
        model.save_pretrained_gguf(
            args.gguf_dir,
            tokenizer,
            quantization_method=args.quant,
        )
        # Unsloth may write into `<gguf_dir>_gguf/` or `<gguf_dir>/` depending on version.
        candidate_dirs = [Path(args.gguf_dir), Path(f"{args.gguf_dir}_gguf")]
        gguf_out_dir = next((d for d in candidate_dirs if d.exists() and list(d.glob("*.gguf"))), Path(args.gguf_dir))
        gguf_files = sorted(gguf_out_dir.glob("*.gguf"))
        print(f"[GGUF] Export complete! Files in {gguf_out_dir}:")
        for p in gguf_files:
            size_gb = p.stat().st_size / (1024 ** 3)
            print(f"  - {p.name} ({size_gb:.2f} GB)")

        model_repo = args.hf_model_repo or (f"{args.hf_user}/jarvis-qwen3-4b-gguf" if args.hf_user else "")
        if args.push and model_repo:
            from huggingface_hub import HfApi

            print(f"[HF] Uploading GGUF folder ({gguf_out_dir}) to https://huggingface.co/{model_repo} ...")
            api = HfApi(token=hf_token)
            api.create_repo(repo_id=model_repo, repo_type="model", exist_ok=True)
            readme_path = gguf_out_dir / "README.md"
            if not readme_path.exists():
                readme_path.write_text(
                    f"# JARVIS-Qwen3-4B ({args.quant.upper()} GGUF)\n\n"
                    "Fine-tuned `Qwen3-4B` desktop assistant for **The J.A.R.V.I.S Notch** + **VoiceOS**.\n\n"
                    "- Base model: `unsloth/Qwen3-4B-unsloth-bnb-4bit`\n"
                    "- Dataset: 10,000+ custom JARVIS tool/Notch/VoiceOS conversations + 15,000+ curated public chat, coding, rewrite & function-calling conversations\n"
                    "- Thinking disabled (`enable_thinking=False`) for instant iGPU inference\n"
                    "- Load in **LM Studio** and pick **JARVIS Qwen3 4B (Custom)** in The J.A.R.V.I.S Notch!\n",
                    encoding="utf-8",
                )
            api.upload_folder(
                folder_path=str(gguf_out_dir),
                repo_id=model_repo,
                repo_type="model",
                allow_patterns=["*.gguf", "README.md", "*.json"],
            )
            print(f"[HF] Done! Load directly in LM Studio by searching: {model_repo}")


if __name__ == "__main__":
    main()
