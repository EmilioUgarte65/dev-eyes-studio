; Dev-eyes Studio - instalador de doble clic (Inno Setup 6). Se arma con herramientas\instalador\armar.ps1
#define Nombre "Dev-eyes Studio"
#ifndef Version
  #define Version "1.0.0"
#endif
[Setup]
AppId={{6F1C7B0E-3C52-4B1B-9E0B-DE7E5500A001}
AppName={#Nombre}
AppVersion={#Version}
AppPublisher=Dev-eyes
DefaultDirName={localappdata}\Programs\{#Nombre}
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Salida}
OutputBaseFilename=Instalar Dev-eyes Studio
SetupIconFile={#Icono}
UninstallDisplayIcon={app}\deveyes.ico
UninstallDisplayName={#Nombre}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RedirectionGuard=no
ExtraDiskSpaceRequired=4500000000
[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
[Files]
Source: "{#Origen}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Uv}"; DestDir: "{app}\motor"; DestName: "uv.exe"; Flags: ignoreversion
Source: "{#Icono}"; DestDir: "{app}"; DestName: "deveyes.ico"; Flags: ignoreversion
[Icons]
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: """{app}\scripts\lanzador.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\{#Nombre}"; Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: """{app}\scripts\lanzador.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\Cerrar {#Nombre}"; Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: """{app}\scripts\lanzador.pyw"" --cerrar"; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\Reparar {#Nombre}"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -NoExit -File ""{app}\scripts\preparar.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\Conectar con Claude"; Filename: "{app}\conectar-claude.bat"; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\Conectar con ChatGPT"; Filename: "{app}\conectar-chatgpt.bat"; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
Name: "{autoprograms}\{#Nombre}\Conectar con Antigravity"; Filename: "{app}\conectar-antigravity.bat"; WorkingDir: "{app}"; IconFilename: "{app}\deveyes.ico"
[Run]
Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: """{app}\scripts\lanzador.pyw"""; WorkingDir: "{app}"; Description: "Abrir {#Nombre}"; Flags: nowait postinstall skipifsilent; Check: Quedo
[UninstallRun]
Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: """{app}\scripts\lanzador.pyw"" --cerrar --silencio"; RunOnceId: "cerrar"; Flags: runhidden skipifdoesntexist waituntilterminated
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\instalar_claude_mcp.ps1"" -Quitar"; RunOnceId: "conector"; Flags: runhidden waituntilterminated; Check: not WizardSilentParam
Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: "-m videostudio.conectar chatgpt --quitar"; WorkingDir: "{app}"; RunOnceId: "conector-chatgpt"; Flags: runhidden skipifdoesntexist waituntilterminated; Check: not WizardSilentParam
Filename: "{app}\motor\venv\Scripts\pythonw.exe"; Parameters: "-m videostudio.conectar antigravity --quitar"; WorkingDir: "{app}"; RunOnceId: "conector-antigravity"; Flags: runhidden skipifdoesntexist waituntilterminated; Check: not WizardSilentParam
[UninstallDelete]
Type: filesandordirs; Name: "{app}\motor"
Type: filesandordirs; Name: "{app}\.cache"
Type: filesandordirs; Name: "{app}\videostudio"
[Code]
var
  Ok: Boolean;
  Error: String;
function Quedo: Boolean;
begin
  Result := Ok;
end;
function WizardSilentParam: Boolean;
begin
  Result := Pos('/SINCLAUDE', Uppercase(GetCmdTail)) > 0;
end;
procedure AlEscribir(const S: String; const E, Primera: Boolean);
var
  P: Integer;
begin
  Log(S);
  if Pos('PASO ', S) = 1 then
  begin
    P := StrToIntDef(Copy(S, 6, 1), 1);
    WizardForm.StatusLabel.Caption := Copy(S, 10, 200);
    WizardForm.FilenameLabel.Caption := 'Paso ' + Copy(S, 6, 3) + ' · la primera vez tarda de 5 a 15 minutos según tu internet';
    WizardForm.ProgressGauge.Position := (WizardForm.ProgressGauge.Max * P) div 7;
  end;
  if Pos('ERROR ', S) = 1 then Error := Copy(S, 7, 400);
end;
procedure CurStepChanged(Paso: TSetupStep);
var
  R: Integer;
  Extra: String;
begin
  if Paso = ssPostInstall then
  begin
    if WizardSilentParam then Extra := ' -SinClaude' else Extra := '';
    WizardForm.ProgressGauge.Style := npbstNormal;
    Ok := ExecAndLogOutput('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\scripts\preparar.ps1') + '"' + Extra,
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, R, @AlEscribir) and (R = 0);
    if not Ok then
    begin
      if Error = '' then Error := 'Algo no se pudo terminar.';
      SuppressibleMsgBox(Error + #13#10#13#10 + 'Puedes terminarlo después desde el menú Inicio: Reparar Dev-eyes Studio.', mbError, MB_OK, IDOK);
    end;
  end;
end;
procedure CurUninstallStepChanged(Paso: TUninstallStep);
var
  R: Integer;
begin
  if Paso = usPostUninstall then
  begin
    Sleep(1500);
    DelTree(ExpandConstant('{app}\motor'), True, True, True);
    DelTree(ExpandConstant('{app}\videostudio'), True, True, True);
    DelTree(ExpandConstant('{app}\.cache'), True, True, True);
    { rutas de mas de 260 letras que DelTree no alcanza (licencias de torch) }
    if DirExists(ExpandConstant('{app}\motor')) then
      Exec(ExpandConstant('{cmd}'), '/c rd /s /q "\\?\' + ExpandConstant('{app}\motor') + '"', '', SW_HIDE, ewWaitUntilTerminated, R);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
procedure CurPageChanged(Id: Integer);
begin
  if (Id = wpFinished) and Ok then
    WizardForm.FinishedLabel.Caption := 'Dev-eyes Studio quedó instalado.' + #13#10#13#10 +
      'Para usarlo desde Claude, cierra la app de Claude por completo y vuelve a abrirla.' + #13#10#13#10 +
      'La primera vez, en Ajustes > Claude Code, inicia sesión con tu cuenta de Claude.';
end;
