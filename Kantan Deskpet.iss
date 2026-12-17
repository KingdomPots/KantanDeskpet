#include "build\version.iss"

#ifdef StudioOnly
  #define AppId "Kantan.Deskpet.Studio"
  #define AppExe "Deskpet.Studio.exe"
  #define ProductName "{cm:StudioName}"
  #define LaunchDescription "{cm:LaunchStudioDescription}"
  #define InstallFolder "Kantan Deskpet Studio"
  #define ProgId "Kantan.Deskpet.Studio.Project"
#else
  #define AppId "Kantan.Deskpet"
  #define AppExe "Kantan Deskpet.exe"
  #define ProductName "{cm:ProductName}"
  #define LaunchDescription "{cm:LaunchDescription}"
  #define InstallFolder "Kantan Deskpet"
  #define ProgId "Kantan.Deskpet.Project"
#endif

#define SetupFileName InstallFolder + " " + AppVersion + " Windows x64 Setup"

[Setup]
AppId={#AppId}
AppName={#ProductName}
AppVersion={#AppVersion}
AppVerName={#ProductName} {#AppVersion}
AppPublisher={#Publisher}
DefaultDirName={localappdata}\Programs\{#InstallFolder}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
WizardStyle=modern
SetupIconFile=icons\Deskpet.ico
OutputDir=dist
OutputBaseFilename={#SetupFileName}
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\{#AppExe}
VersionInfoVersion={#FileVersion}
VersionInfoProductVersion={#FileVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoCompany={#Publisher}
VersionInfoDescription={#InstallFolder} Setup
VersionInfoProductName={#InstallFolder}

[Files]
#ifdef StudioOnly
Source: "dist\Kantan Deskpet Studio\*"; DestDir: "{app}"; Excludes: "*.pdb"; Flags: ignoreversion recursesubdirs createallsubdirs
#else
Source: "dist\Kantan Deskpet\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef IncludeProduction
Source: "production\artifacts\studio\*"; DestDir: "{app}\studio"; Excludes: "*.pdb"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "production\artifacts\player\*"; DestDir: "{app}\player"; Excludes: "*.pdb"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "chinesesimplified"; MessagesFile: "translations\ChineseSimplified.isl"
Name: "chinesetraditional"; MessagesFile: "translations\ChineseTraditional.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
english.ProductName=Kantan Deskpet
russian.ProductName=Kantan Deskpet
chinesesimplified.ProductName=简单桌宠
chinesetraditional.ProductName=簡單桌寵
japanese.ProductName=簡単デスクペット
english.ProjectName=Kantan Deskpet project
russian.ProjectName=Проект Kantan Deskpet
chinesesimplified.ProjectName=简单桌宠项目
chinesetraditional.ProjectName=簡單桌寵專案
japanese.ProjectName=簡単デスクペット プロジェクト
english.LaunchDescription=Launch Kantan Deskpet
russian.LaunchDescription=Запустить Kantan Deskpet
chinesesimplified.LaunchDescription=启动简单桌宠
chinesetraditional.LaunchDescription=啟動簡單桌寵
japanese.LaunchDescription=簡単デスクペットを起動

english.StudioName=Kantan Deskpet Studio
russian.StudioName=Kantan Deskpet Студия
chinesesimplified.StudioName=简单桌宠 工作室
chinesetraditional.StudioName=簡單桌寵 工作室
japanese.StudioName=簡単デスクペット スタジオ

english.LaunchStudioDescription=Launch Kantan Deskpet Studio
russian.LaunchStudioDescription=Запустить Kantan Deskpet Студия
chinesesimplified.LaunchStudioDescription=启动简单桌宠工作室
chinesetraditional.LaunchStudioDescription=啟動簡單桌寵工作室
japanese.LaunchStudioDescription=簡単デスクペット スタジオを起動

[Icons]
Name: "{userprograms}\{#ProductName}"; Filename: "{app}\{#AppExe}"
#if defined(IncludeProduction) && !defined(StudioOnly)
Name: "{userprograms}\{cm:StudioName}"; Filename: "{app}\studio\Deskpet.Studio.exe"
#endif

[Registry]
Root: HKCU; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueData: "{cm:ProjectName}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueData: """{app}\{#AppExe}"",0"
Root: HKCU; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\.deskpet\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#LaunchDescription}"; Flags: postinstall nowait skipifsilent
