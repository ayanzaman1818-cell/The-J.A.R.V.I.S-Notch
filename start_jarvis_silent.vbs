' Silent Windows Startup Launcher for The J.A.R.V.I.S Notch
' Starts main.py in Python 3.15 without a console window (skips if already running).
Option Explicit

Dim wmi, procs, p, alreadyRunning
alreadyRunning = False
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT CommandLine FROM Win32_Process WHERE Name='python.exe' OR Name='pythonw.exe'")
For Each p In procs
    If Not IsNull(p.CommandLine) Then
        If InStr(1, p.CommandLine, "main.py", vbTextCompare) > 0 And InStr(1, p.CommandLine, "jarvis", vbTextCompare) > 0 Then
            alreadyRunning = True
            Exit For
        End If
    End If
Next

If Not alreadyRunning Then
    Dim sh
    Set sh = CreateObject("WScript.Shell")
    sh.CurrentDirectory = "g:\jarvis"
    sh.Run """C:\Users\Ayan\AppData\Local\Programs\Python\Python315\pythonw.exe"" ""g:\jarvis\main.py""", 0, False
End If
