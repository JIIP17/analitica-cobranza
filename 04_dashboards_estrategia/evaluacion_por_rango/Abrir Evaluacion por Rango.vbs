' Abre la pagina "Evaluacion por Rango" sin ventana negra (doble clic). Equipo, 2026-11-17, pedido de Analista.
' Corre servidor_evaluacion.py con el pythonw del PATH (el mismo Python del Informe de KPIs) y abre
' http://127.0.0.1:5005/ en el navegador. El programa se apaga solo al cerrar la pestana.
Option Explicit
Dim sh, fso, carpeta, script
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
carpeta = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = carpeta
script = """" & carpeta & "\servidor_evaluacion.py"" --abrir"
On Error Resume Next
sh.Run "pythonw " & script, 0, False
If Err.Number <> 0 Then
    Err.Clear
    sh.Run "python " & script, 0, False
    If Err.Number <> 0 Then
        MsgBox "No se encontro Python en el PATH (ni pythonw ni python)." & vbCrLf & vbCrLf & _
               "Para ver el detalle, abre 'Lanzar Evaluacion por Rango (ver detalle).bat'.", vbCritical, "Evaluacion por Rango"
    End If
End If
