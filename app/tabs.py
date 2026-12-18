# -*- coding: utf-8 -*-
"""Áreas (abas) dos aplicativos: classificação determinística em até 10 áreas,
com subgrupos (sub-abas) para áreas com muitos apps.

Ordem de decisão:
1. category (enriquecimento IA) — mapeada para a área canônica
2. regras heurísticas sobre nome/publisher/ids/fonte (primeira que casar vence)
3. "Outros"
"""
import re

AREAS = [
    "Desenvolvimento",
    "Audiovisual",
    "Imagem e Design",
    "Escritório",
    "Comunicação",
    "Internet e Nuvem",
    "Segurança e Sistema",
    "IA e Assistentes",
    "Mídia e Entretenimento",
    "Outros",
]

# categoria vinda da IA (minúscula, sem acentos) -> área canônica
CAT_TO_AREA = {
    "desenvolvimento": "Desenvolvimento",
    "dev": "Desenvolvimento",
    "programacao": "Desenvolvimento",
    "audiovisual": "Audiovisual",
    "streaming": "Audiovisual",
    "video": "Audiovisual",
    "audio": "Audiovisual",
    "midia": "Mídia e Entretenimento",
    "design": "Imagem e Design",
    "imagem": "Imagem e Design",
    "graficos": "Imagem e Design",
    "escritorio": "Escritório",
    "documentos": "Escritório",
    "comunicacao": "Comunicação",
    "internet": "Internet e Nuvem",
    "nuvem": "Internet e Nuvem",
    "rede": "Internet e Nuvem",
    "redeservidor": "Internet e Nuvem",
    "servidor": "Internet e Nuvem",
    "seguranca": "Segurança e Sistema",
    "sistema": "Segurança e Sistema",
    "utilitarios": "Segurança e Sistema",
    "ia": "IA e Assistentes",
    "assistentes": "IA e Assistentes",
    "jogos": "Mídia e Entretenimento",
    "entretenimento": "Mídia e Entretenimento",
    "outro": "Outros",
}

# (área, regex) em ordem — primeira que casar vence. Tokens específicos antes de genéricos.
RULES = [
    ("IA e Assistentes",
     r"copilot|kimi|ollama|openai|chatgpt|\bgpt\b|claude|gemini|deepseek|perplexity|"
     r"anthropic|lm studio|whisper|stable diffusion|comfyui|\bjan\b|aider|opencode|"
     r"codex\b|windsurf|antigravity|\bcursor\b|qwen|\bllama\b|mistral|fastembed|"
     r"hugging|langchain|\bsora\b|\brunway\b|elevenlabs|sunohai|suno|descript|"
     r"otter\.ai|fireflies|speech|transcri|hermes|transformers|captions"),
    ("Audiovisual",
     r"obs studio|vmix|davinci|\bresolve\b|premiere|after effects|media encoder|"
     r"audition|ndi|ffmpeg|ffprobe|ffplay|yt-dlp|atem|blackmagic|decklink|handbrake|"
     r"reaper|protools|bitwig|ableton|fl studio|cubase|studio one|\breason\b|"
     r"audacity|vegas|final cut|capcut|shotcut|kdenlive|wirecast|vdo|streamlab|"
     r"broadcast|liveu|teradek|mackie|focusrite|presonus|behringer|traktor|serato|"
     r"mediainfo|mkvtoolnix|k-lite|codec pack|hevc|\bav1\b|scenedetect|pyscene|"
     r"datavideo|zararadio"),
    ("Imagem e Design",
     r"photoshop|lightroom|illustrator|indesign|gimp|inkscape|krita|affinity|"
     r"corel|figma|\bsketch\b|darktable|capture one|blender|cinema 4d|zbrush|"
     r"substance|\bmaya\b|houdini|paint\.net|irfanview|xnview|imageglass|rawtherapee|"
     r"lightzone|luminar|acdsee|photomatix|ptgui|hugin|fresco|adobe express"),
    ("Escritório",
     r"microsoft office|microsoft 365|\bword\b|\bexcel\b|powerpoint|outlook|onenote|"
     r"\baccess\b|\bpublisher\b|libreoffice|openoffice|wps office|onlyoffice|"
     r"adobe acrobat|\bpdf\b|pdfxchange|foxit|nitro pdf|sumatra|okular|typora|"
     r"notion|obsidian|evernote|joplin|logseq|scrivener|grammarly|deepl|linguee|"
     r"abbyy|readiris|ocr|dictionary"),
    ("Comunicação",
     r"teams|slack|discord|whatsapp|telegram|\bsignal\b|zoom|skype|\bmeet\b|webex|"
     r"thunderbird|em client|mailbird|wechat|viber|messenger|jitsi|bluejeans|"
     r"goto meeting|mumble|ventrilo"),
    ("Internet e Nuvem",
     r"chrome|chromium|firefox|brave|vivaldi|\bedge\b|\bopera\b|tor browser|waterfox|"
     r"librewolf|rclone|onedrive|dropbox|gdrive|google drive|mega\b|icloud|nextcloud|"
     r"owncloud|qbit|qbittorrent|transmission|deluge|utorrent|bittorrent|jdownloader|"
     r"aria2|wget|winscp|filezilla|sftp|tailscale|zerotier|wireguard|openvpn|\bvpn\b|"
     r"cloudflare|ngrok|noip|duckdns|syncthing|resilio|localsend|teamviewer|anydesk|"
     r"rustdesk|parsec|teracopy|fastcopy|robocopy|\bcurl\b|wireshark|\bnmap\b|"
     r"putty|mobaxterm|httrack|infatica"),
    ("Segurança e Sistema",
     r"antivirus|defender|malwarebytes|malware|avast|\bavg\b|avira|kaspersky|norton|"
     r"eset|bitdefender|mcafee|hitmanpro|zonealarm|firewall|sandboxie|bitwarden|"
     r"keepass|1password|lastpass|dashlane|veracrypt|ccleaner|revo uninstaller|"
     r"geek uninstaller|glary|wise care|treesize|wiztree|windirstat|\beverything\b|"
     r"hwinfo|cpu-z|\bgpuz\b|crystaldisk|speedfan|autoruns|sysinternals|process explorer|"
     r"ninite|patchmypc|unigetui|chocolatey|winget\b|\bscoop\b|7zip|7-zip|winrar|"
     r"peazip|bandizip|nanazip|macrium|easeus|aomei|restic|duplicati|recuva|"
     r"beyond compare|winmerge|\bmeld\b|sandboxie|fences|start11|displayfusion|"
     r"powertoys|autohotkey|sharex|snagit|greenshot|flameshot|\bditto\b|f\.lux|"
     r"keyboard|driver|nvidia|\bamd\b|\bintel\b|logitech|razer|steelseries|corsair|"
     r"icue|armoury|msi afterburner|rtss|realtek|gigabyte|\basus\b|freefilesync|"
     r"aslr|compatibility fix"),
    ("Desenvolvimento",
     r"visual studio|vscode|vs code|pycharm|intellij|webstorm|phpstorm|goland|"
     r"clion|\brider\b|rubymine|eclipse|netbeans|sublime|notepad\+\+|\bvim\b|"
     r"neovim|\bnvim\b|emacs|\bgit\b|github|gitlab|node|npm|python|\bpip\b|"
     r"pycharm|\brust\b|cargo|golang|\bgo\b|\bjava\b|jdk|openjdk|dotnet|\.net\b|"
     r"docker|podman|kubernetes|kubectl|\bhelm\b|terraform|ansible|vagrant|"
     r"postgres|mysql|mariadb|sqlite|mongodb|\bredis\b|dbeaver|postman|insomnia|"
     r"\bwsl\b|ubuntu|mingw|msys|cygwin|cmake|\bmake\b|\bgcc\b|\bgdb\b|clang|"
     r"\bllvm\b|deno|\bbun\b|yarn|pnpm|pipx|\buv\b|uvx|nvm|pyenv|conda|anaconda|"
     r"miniconda|jupyter|spyder|rstudio|powershell|windows terminal|\bterminal\b|"
     r"console|vcpkg|nuget|\bhugo\b|jekyll|mkdocs|sphinx|swagger|nginx|apache|"
     r"iis|caddy|vite|webpack|eslint|prettier|typescript|babel|\bdart\b|scalar|"
     r"gitk|\btig\b|\bfd\b|\brg\b|httpx|code tunnel|start ssh|ssh agent|ssh pageant"),
    ("Mídia e Entretenimento",
     r"vlc|\bmpv\b|potplayer|gom player|plex|jellyfin|emby|kodi|spotify|itunes|"
     r"foobar|musicbee|winamp|aimp|deezer|tidal|apple music|audible|kindle|calibre|"
     r"steam|epic games|gog galaxy|origin|ea app|battle\.net|ubisoft|retroarch|"
     r"dolphin|pcsx2|rpcs3|yuzu|ryujinx|citra|emulator|bluestacks|gameloop|"
     r"moonlight|sunshine|geforce now"),
]


def _texto(app: dict) -> str:
    return " ".join(x for x in (app.get("name"), app.get("publisher"),
                                app.get("winget_id"), app.get("choco_id"),
                                app.get("source")) if x).lower()


def area_of(app: dict) -> str:
    """Área canônica do app (uma das AREAS)."""
    cat = (app.get("category") or "").strip().lower()
    if cat:
        a = CAT_TO_AREA.get(cat)
        if a:
            return a
    t = _texto(app)
    for area, rx in RULES:
        if re.search(rx, t):
            return area
    return "Outros"


# ---------------------------------------------------------------- sub-abas
# Só aparecem quando a área tem mais apps que SUB_THRESHOLD (e 2+ subgrupos).
SUB_THRESHOLD = 25

SUB_RULES: dict[str, list[tuple[str, str]]] = {
    "Desenvolvimento": [
        ("Editores e IDEs",
         r"visual studio|vscode|vs code|pycharm|intellij|webstorm|phpstorm|goland|"
         r"clion|rider|rubymine|eclipse|netbeans|sublime|notepad\+\+|vim|neovim|"
         r"nvim|emacs|windows terminal|terminal"),
        ("Linguagens e CLIs",
         r"python|pip|node|npm|rust|cargo|golang|\bgo\b|java|jdk|openjdk|dotnet|"
         r"\.net|deno|bun|yarn|pnpm|pipx|uv|nvm|pyenv|conda|anaconda|miniconda|"
         r"git\b|github|gitlab|powershell|bash|cmake|make|gcc|gdb|clang|llvm|"
         r"mingw|msys|cygwin|vcpkg|nuget|jupyter"),
        ("Bancos e Dados",
         r"postgres|mysql|mariadb|sqlite|mongodb|redis|dbeaver|sql server|ssms|"
         r"sqlite|studio 3t|datagrip|etl|kafka|rabbitmq"),
        ("Serviços e Infra",
         r"docker|podman|kubernetes|kubectl|helm|terraform|ansible|vagrant|nginx|"
         r"apache|caddy|iis|cloud|aws|azure|vercel|netlify"),
        ("Geral", r""),
    ],
    "Audiovisual": [
        ("Vídeo e Edição",
         r"obs|vmix|davinci|resolve|premiere|after effects|media encoder|vegas|"
         r"final cut|capcut|shotcut|kdenlive|handbrake|codec|encoder|vdo|wirecast|"
         r"decklink|atem|av1|hevc"),
        ("Áudio e Música",
         r"audition|reaper|protools|bitwig|ableton|fl studio|cubase|studio one|"
         r"reason|audacity|mackie|focusrite|presonus|behringer|traktor|serato|midi"),
        ("Streaming e Broadcast",
         r"ndi|streaming|streamlab|broadcast|liveu|teradek|blackmagic|twitch|youtube"),
        ("Conversão e Ferramentas",
         r"ffmpeg|ffprobe|ffplay|yt-dlp|mediainfo|mkvtoolnix|converter|demux|remux"),
    ],
    "Internet e Nuvem": [
        ("Navegadores",
         r"chrome|chromium|firefox|brave|vivaldi|edge|opera|tor browser|waterfox|"
         r"librewolf"),
        ("Nuvem e Sincronização",
         r"onedrive|dropbox|gdrive|google drive|mega|icloud|nextcloud|owncloud|"
         r"sync|rclone|syncthing|resilio|localsend"),
        ("Download e Transferência",
         r"qbit|qbittorrent|transmission|deluge|utorrent|bittorrent|jdownloader|"
         r"aria2|wget|winscp|filezilla|sftp|curl|teracopy|fastcopy|robocopy"),
        ("Rede e Acesso Remoto",
         r"tailscale|zerotier|wireguard|openvpn|vpn|cloudflare|ngrok|noip|duckdns|"
         r"teamviewer|anydesk|rustdesk|parsec|wireshark|nmap|putty|mobaxterm"),
    ],
    "Segurança e Sistema": [
        ("Segurança e Senhas",
         r"antivirus|defender|malware|avast|avira|kaspersky|norton|eset|bitdefender|"
         r"mcafee|malwarebytes|hitmanpro|zonealarm|firewall|sandboxie|veracrypt|"
         r"bitwarden|keepass|1password|lastpass|dashlane"),
        ("Utilitários",
         r"ccleaner|revo|geek|glary|wise care|treesize|wiztree|windirstat|everything|"
         r"hwinfo|cpu-z|gpuz|crystaldisk|speedfan|autoruns|sysinternals|7zip|7-zip|"
         r"winrar|peazip|bandizip|nanazip|sharex|snagit|greenshot|flameshot|ditto|"
         r"beyond compare|winmerge|meld|fences|start11|displayfusion|powertoys|"
         r"autohotkey|f\.lux|keyboard|mouse|clipboard"),
        ("Instaladores e Atualizadores",
         r"winget|unigetui|chocolatey|scoop|ninite|patchmypc|updater|installer|"
         r"windows update"),
        ("Hardware e Drivers",
         r"driver|nvidia|amd|intel|logitech|razer|steelseries|corsair|icue|armoury|"
         r"msi|rtss|gigabyte|asus|realtek|printer|scanner|bluetooth|usb"),
        ("Backup e Recuperação",
         r"backup|macrium|easeus|aomei|restic|duplicati|recuva|recovery"),
    ],
    "Escritório": [
        ("Office e Editores",
         r"office|microsoft 365|word|excel|powerpoint|libreoffice|openoffice|"
         r"wps office|onlyoffice|notepad|typora|access|publisher"),
        ("PDF e Documentos",
         r"acrobat|pdf|foxit|nitro|sumatra|okular|abbyy|readiris|ocr"),
        ("Notas e Conhecimento",
         r"onenote|notion|obsidian|evernote|joplin|logseq|scrivener|grammarly|"
         r"deepl|linguee|dictionary"),
        ("E-mail e Agenda",
         r"outlook|thunderbird|em client|mailbird|calendar|agenda"),
    ],
    "Comunicação": [
        ("Chat e Mensagens",
         r"discord|whatsapp|telegram|signal|wechat|viber|messenger|mumble|ventrilo|"
         r"slack|line"),
        ("Reuniões e Vídeo",
         r"teams|zoom|skype|meet|webex|jitsi|bluejeans|goto meeting"),
        ("E-mail",
         r"outlook|thunderbird|em client|mailbird"),
    ],
    "Imagem e Design": [
        ("Edição de Imagem",
         r"photoshop|lightroom|gimp|krita|affinity|darktable|capture one|rawtherapee|"
         r"lightzone|luminar|acdsee|photomatix|ptgui|hugin|paint\.net"),
        ("Vetor e UI/UX",
         r"illustrator|inkscape|corel|figma|sketch|adobe express|fresco|xd\b"),
        ("3D e Animação",
         r"blender|cinema 4d|zbrush|substance|maya|houdini"),
        ("Publicação e Visualizadores",
         r"indesign|publisher|irfanview|xnview|imageglass|acdsee"),
    ],
    "IA e Assistentes": [
        ("Assistentes e Copilotos",
         r"copilot|kimi|claude|codex|opencode|aider|windsurf|antigravity|cursor|"
         r"copilot|assistente|hermes"),
        ("Modelos e Geração",
         r"ollama|openai|chatgpt|gpt|gemini|deepseek|perplexity|qwen|llama|mistral|"
         r"whisper|stable diffusion|comfyui|elevenlabs|suno|descript|runway|sora"),
        ("Infra de IA",
         r"fastembed|hugging|langchain|jan|lm studio|anthropic|speech|transcri"),
    ],
    "Mídia e Entretenimento": [
        ("Players de Vídeo", r"vlc|mpv|potplayer|gom player|plex|jellyfin|emby|kodi"),
        ("Música e Podcasts", r"spotify|itunes|foobar|musicbee|winamp|aimp|deezer|tidal|apple music"),
        ("Jogos", r"steam|epic games|gog|origin|ea app|battle\.net|ubisoft|retroarch|dolphin|pcsx2|rpcs3|yuzu|ryujinx|citra|emulator|bluestacks|gameloop|moonlight|sunshine|geforce now"),
        ("Livros e Audiobooks", r"audible|kindle|calibre"),
    ],
}


def sub_of(area: str, app: dict) -> str:
    """Subgrupo do app dentro da área (usado quando a área tem sub-abas)."""
    rules = SUB_RULES.get(area)
    if not rules:
        return ""
    t = _texto(app)
    for nome, rx in rules:
        if rx and re.search(rx, t):
            return nome
    return "Geral"
