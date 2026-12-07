Option Explicit
Dim fs, shell, root, release, stream, pattern, runtime, script
Set fs = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fs.GetParentFolderName(WScript.ScriptFullName)
If fs.FileExists(fs.BuildPath(root, "current.txt")) Then
    Set stream = fs.OpenTextFile(fs.BuildPath(root, "current.txt"), 1)
    release = stream.ReadAll
    stream.Close
    ' The installer writes a single directory name followed by a line ending.
    ' VBScript's Trim removes spaces only.
    If Right(release, 1) = vbLf Then release = Left(release, Len(release) - 1)
    If Right(release, 1) = vbCr Then release = Left(release, Len(release) - 1)
    release = Trim(release)
    Set pattern = New RegExp
    pattern.Pattern = "^[A-Za-z0-9._-]+$"
    If Not pattern.Test(release) Or release = "." Or release = ".." Then
        MsgBox "Rewind could not read the installed version. Run Rewind Setup again in the same folder.", 16, "Rewind IPTV"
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
