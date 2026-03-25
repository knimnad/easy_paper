#define GeminiApiKey GetEnv("GEMINI_API_KEY")
#if GeminiApiKey == ""
  #error "GEMINI_API_KEY environment variable is empty. Set it before compiling installer."
#endif

[Setup]
AppId={{3E660E21-53D8-4E8A-9A5A-8F7EAA8C3E01}
AppName=Easy Paper
AppVersion=1.0.0
AppPublisher=Easy Paper
DefaultDirName={autopf}\Easy Paper
DefaultGroupName=Easy Paper
OutputDir=Output
OutputBaseFilename=EasyPaperSetup
SetupIconFile=..\assets\desktop_icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\EasyPaper.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\EasyPaper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\assets\desktop_icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Easy Paper\Easy Paper"; Filename: "{app}\EasyPaper.exe"; IconFilename: "{app}\desktop_icon.ico"
Name: "{autodesktop}\Easy Paper"; Filename: "{app}\EasyPaper.exe"; IconFilename: "{app}\desktop_icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\EasyPaper.exe"; Description: "Launch Easy Paper"; Flags: nowait postinstall skipifsilent

[Code]
function JsonEscape(const S: string): string;
var
  I: Integer;
  C: Char;
begin
  Result := '';
  for I := 1 to Length(S) do
  begin
    C := S[I];
    case C of
      '\': Result := Result + '\\';
      '"': Result := Result + '\"';
    else
      Result := Result + C;
    end;
  end;
end;

procedure WriteBundledSettings;
var
  SettingsDir: string;
  SettingsFile: string;
  Content: string;
begin
  SettingsDir := GetEnv('USERPROFILE') + '\\.easy_paper';
  if not DirExists(SettingsDir) then
    ForceDirectories(SettingsDir);

  SettingsFile := SettingsDir + '\\settings.json';

  Content :=
    '{' + #13#10 +
    '  "gemini_api_key": "' + JsonEscape('{#GeminiApiKey}') + '",' + #13#10 +
    '  "gemini_model": "gemini-2.5-flash",' + #13#10 +
    '  "groq_api_key": "",' + #13#10 +
    '  "groq_model": "meta-llama/llama-4-scout-17b-16e-instruct",' + #13#10 +
    '  "active_provider": "gemini",' + #13#10 +
    '  "default_export_dir": "' + JsonEscape(ExpandConstant('{userdocs}')) + '",' + #13#10 +
    '  "max_image_width_inches": 2.8,' + #13#10 +
    '  "font_name": "Times New Roman",' + #13#10 +
    '  "font_size_pt": 11,' + #13#10 +
    '  "option_columns": 2,' + #13#10 +
    '  "paper_title": "Examination Paper"' + #13#10 +
    '}' + #13#10;

  SaveStringToFile(SettingsFile, Content, False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    WriteBundledSettings;
end;

