' Roda o robo sem abrir janela do PowerShell
pasta = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
cmd = "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & pasta & "\executar.ps1"""
WScript.Quit CreateObject("WScript.Shell").Run(cmd, 0, True)
