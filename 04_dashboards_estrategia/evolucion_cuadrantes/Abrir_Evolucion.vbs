' Abre la página de evolucion de pagos por cuadrante sin ventana negra: doble clic (copia del lanzador del informe de gestiones; Equipo, 2-nov-2026, pedido de Analista).
' Corre Abrir_Evolucion.pyw con el pythonw del PATH: el mismo Python que usa la consola y Lanzar_Evolucion.bat.
' Se abre por aquí porque, si al .pyw lo abre el Python de la Microsoft Store, lo que ese Python arranca no ve los
' paquetes (flask) del Python de la consola.
Option Explicit
Dim sh, fso, carpeta, lanzador
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
carpeta = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = carpeta
lanzador = """" & carpeta & "\Abrir_Evolucion.pyw"" --desde-vbs"
On Error Resume Next
sh.Run "pythonw " & lanzador, 0, False
If Err.Number <> 0 Then
    Err.Clear
    sh.Run "python " & lanzador, 0, False
    If Err.Number <> 0 Then
        MsgBox "No se encontró Python en el PATH (ni pythonw ni python)." & vbCrLf & vbCrLf & _
               "Para ver el detalle, abre Lanzar_Evolucion.bat.", vbCritical, "Evolucion de pagos por cuadrante"
    End If
End If
