Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = scriptDir
pythonExe = scriptDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pythonExe) Then
    pythonExe = scriptDir & "\.venv\Scripts\python.exe"
End If
WshShell.Run """" & pythonExe & """ """ & scriptDir & "\app.py""", 0, False
