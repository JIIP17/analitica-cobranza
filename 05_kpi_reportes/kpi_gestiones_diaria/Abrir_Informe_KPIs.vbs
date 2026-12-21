' Abre la página del informe de KPIs de gestiones diarias sin ventana negra: doble clic (ANALISIS-030, pedido de Analista, 2026-10-31).
' Corre Abrir_Informe_KPIs.pyw con el pythonw del PATH: el mismo Python que usa la consola y Lanzar_Informe_KPIs.bat.
' Se abre por aquí porque, si al .pyw lo abre el Python de la Microsoft Store, lo que ese Python arranca no ve los
' paquetes (flask) del Python de la consola.
Option Explicit
Dim sh, fso, carpeta, lanzador
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
carpeta = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = carpeta
lanzador = """" & carpeta & "\Abrir_Informe_KPIs.pyw"" --desde-vbs"
On Error Resume Next
sh.Run "pythonw " & lanzador, 0, False
If Err.Number <> 0 Then
    Err.Clear
    sh.Run "python " & lanzador, 0, False
    If Err.Number <> 0 Then
        MsgBox "No se encontró Python en el PATH (ni pythonw ni python)." & vbCrLf & vbCrLf & _
               "Para ver el detalle, abre Lanzar_Informe_KPIs.bat.", vbCritical, "Informe de KPIs de gestiones diarias"
    End If
End If
