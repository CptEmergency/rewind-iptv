Option Explicit
Dim fs, shell, root, release, stream, pattern, runtime, script
Set fs = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fs.GetParentFolderName(WScript.ScriptFullName)
If fs.FileExists(fs.BuildPath(root, "current.txt")) Then
    Set stream = fs.OpenTextFile(fs.BuildPath(root, "current.txt"), 1)
    release = Trim(stream.ReadAll)
    stream.Close
    Set pattern = New RegExp
    pattern.Pattern = "^[A-Za-z0-9._-]+$"
    If Not pattern.Test(release) Or release = "." Or release = ".." Then
        MsgBox "The installed release pointer is invalid. Run Install Rewind.cmd again.", 16, "Rewind IPTV"
        WScript.Quit 1
    End If
    root = fs.BuildPath(fs.BuildPath(root, "releases"), release)
End If
runtime = fs.BuildPath(root, "runtime\pythonw.exe")
script = fs.BuildPath(root, "windows-bootstrap.py")
If Not fs.FileExists(runtime) Or Not fs.FileExists(script) Then
    MsgBox "Extract the entire Windows ZIP before starting Rewind IPTV.", 16, "Rewind IPTV"
    WScript.Quit 1
End If
shell.CurrentDirectory = root
shell.Run Chr(34) & runtime & Chr(34) & " " & Chr(34) & script & Chr(34), 1, False
