# 開 sshd：讓別台 ssh 進來

服務卡：要讓別台 ssh 進這台時，這台要先有 sshd 在跑。照平台查暫時開／關、常駐、公鑰放哪。

| 項目 | 內容 |
|---|---|
| 服務 | sshd；Linux、Windows、macOS 聽 22，WSL 聽 2222，Termux 聽 8022 |
| 連線 | 一律走 tailnet，不開到公網，見 [remote-access〈判準〉](README.md#判準) |
| 操作者 | 人（terminal、VS Code Remote-SSH）或 agent（ssh 指令、`ssh -R` 轉發） |
| 用完收什麼 | 只是臨時讓人連進來的話，照下表「關」那欄關掉 |

## 總覽

| 平台 | 暫時開 | 關 | 常駐 | port |
|---|---|---|---|---|
| [Linux（有 root）](#linux有-root) | `sudo systemctl start ssh` | `sudo systemctl stop ssh.socket ssh.service` | 裝好預設就常駐 | 22 |
| [WSL](#wsl) | `sudo systemctl start ssh.socket` | `sudo systemctl stop ssh.socket ssh.service` | 裝好預設就常駐 | 2222 |
| [Linux（沒有 root）](#linux沒有-root) | `/usr/sbin/sshd -D -f ~/.sshd/sshd_config` | Ctrl+C | 要管理員 | 自選 ≥ 1024 |
| [Termux](#termux) | `sshd` | `pkill sshd` | Termux:Boot | 8022 |
| [Windows](#windows) | `Start-Service sshd` | `Stop-Service sshd` | `Set-Service -Name sshd -StartupType 'Automatic'` | 22 |
| [macOS](#macos) | 系統設定 → 一般 → 共享 → 遠端登入 | 同一處關掉 | 開了就常駐 | 22 |

公鑰放哪、權限怎麼設見[公鑰放哪、權限](#公鑰放哪權限)。連的那一方的 `~/.ssh/config` 要寫對 `User` 和 `Port`，見 [`home/private_dot_ssh/private_config.tmpl`](../../../home/private_dot_ssh/private_config.tmpl)。常用的主機寫在加密的 `home/.ssh-hosts.age`，apply 時解密插進那份；只在一台臨時用的才寫在那台的 `~/.ssh/config.local`，不進 git，`chezmoi apply` 也不會蓋掉。

改加密的 Host 段要在 init 時貼過 age key 的機器上做（chezmoi 設定裡有 `[age]` 才能加解密）。用 [`chezmoi edit-encrypted`](https://www.chezmoi.io/reference/commands/edit-encrypted/)：解密到暫存目錄、開編輯器，存檔關掉後再加密回去：

```bash
chezmoi edit-encrypted "$(chezmoi source-path)/.ssh-hosts.age"
chezmoi apply ~/.ssh/config
```

然後到 `chezmoi cd` 的 repo 裡 commit `home/.ssh-hosts.age`。

## 公鑰放哪、權限

權限不對時 sshd 不讀那個檔，連線只會回 `Permission denied (publickey)`。

| 被連的那台 | 公鑰放哪 | 權限 |
|---|---|---|
| Linux、macOS、Termux | `~/.ssh/authorized_keys` | `chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys` |
| Windows，管理員帳號（Administrators 群組） | `C:\ProgramData\ssh\administrators_authorized_keys`，放使用者目錄的不會被讀 | 系統管理員 PowerShell：`icacls.exe "$env:ProgramData\ssh\administrators_authorized_keys" /inheritance:r /grant "Administrators:F" /grant "SYSTEM:F"` |
| Windows，一般帳號 | `C:\Users\<使用者>\.ssh\authorized_keys` | 預設就對 |

Windows 帳號是不是管理員：`net localgroup administrators` 的清單裡有沒有它。
`icacls` 回找不到 `Administrators` 時換成 SID `*S-1-5-32-544`（2026-11-20 繁中 Windows 11 用 `Administrators` 可以）。

## authorized_keys 由公鑰清單決定

這台有 age key，而且是 Linux、WSL 勾了 openssh-server，或原生 Termux，`chezmoi apply` 把 `~/.ssh/authorized_keys`（權限 600）寫成：
repo 的公鑰清單 [`home/.chezmoidata/authorized-keys.yaml`](../../../home/.chezmoidata/authorized-keys.yaml)
加上這台的 `~/.ssh/authorized_keys.local`（不進 git，沒有就當空的）。其他行會被拿掉。

- **清單只放本人裝置的 key。** 清單裡的每一把都能登入每台已配置主機；公司發的 key、agent 或程式用的 key 不放。GitHub 帳號上的 key 只管 push，不會變成登入用的 key。
- 新裝置：公鑰加一行進清單（見 Runbook 的[放 SSH key](../../new-machine-setup.md#22可選放-ssh-key)），其他台下次 apply 就認得它。
- 收回：從清單刪掉那一行，各台下次 apply 就拿掉；有加在 GitHub 上的，也從 GitHub 刪。
- 只有這台要放行的 key（例如別人的、還沒查清楚來源的）寫進 `~/.ssh/authorized_keys.local`。直接加進 `authorized_keys` 的行（例如 `ssh-copy-id`）下次 apply 會被拿掉；
  chezmoi 發現檔案被改過會先問要不要覆蓋，在那之前把那行搬進 local 檔。
- **第一次換成清單之前**，這台 `authorized_keys` 裡清單以外還要留的 key 先搬進 `authorized_keys.local`，不然第一次 apply 就被拿掉。
- 清單是空的或有一行不像公鑰時，apply 會失敗，`authorized_keys` 不動。
- **沒有 age key 的機器不管 `authorized_keys`**（#502），現有的檔不動。這是為了沒 fork 直接用的人：不會被換成作者裝置的公鑰清單。
  代價：自己的機器 `chezmoi init` 時 age key 留空（不信任的機器），要從自己的裝置 SSH 進去，得手動把公鑰放進 `~/.ssh/authorized_keys`。
- Windows 不自動寫：管理員帳號的 `administrators_authorized_keys` 要系統管理員權限，照[公鑰放哪、權限](#公鑰放哪權限)手動放。

樣板：[`home/private_dot_ssh/private_authorized_keys.tmpl`](../../../home/private_dot_ssh/private_authorized_keys.tmpl)，哪些機器部署寫在 `home/.chezmoiignore`。

## Linux（有 root）

Debian、Ubuntu 的服務叫 `ssh`，沒裝先 `sudo apt install openssh-server`。

```bash
sudo systemctl start ssh                        # 暫時開
sudo systemctl stop ssh.socket ssh.service      # 關（只停 ssh.service 的話，下一條連線又會把它叫起來）
sudo systemctl enable --now ssh.socket          # 常駐（Ubuntu 22.10 之後，裝好就是這樣）
systemctl status ssh                            # 確認在跑
ss -ltn 'sport = :22'                           # 確認在聽 22
```

- **Ubuntu 22.10 之後是 socket activation**：常駐的是 `ssh.socket`，有連線進來才起 `ssh.service`，
  所以 `ssh.service` 顯示 `disabled` 是正常的。不是 Ubuntu 的 Debian 系照舊 `sudo systemctl enable --now ssh`。
- 公鑰：本人裝置的 key 加進公鑰清單，見[authorized_keys 由公鑰清單決定](#authorized_keys-由公鑰清單決定)；只給這台的加進 `~/.ssh/authorized_keys.local`。沒勾 openssh-server 的機器 chezmoi 不管 `authorized_keys`，照舊 `ssh-copy-id <使用者>@<這台>` 或照[公鑰放哪、權限](#公鑰放哪權限)手動加。
- 改了 `/etc/ssh/sshd_config` 先 `sudo sshd -t` 檢查，再 `sudo systemctl restart ssh`。

出處：[Ubuntu Server〈OpenSSH server〉](https://ubuntu.com/server/docs/how-to/security/openssh-server/)、
[sshd now uses socket-based activation](https://discourse.ubuntu.com/t/sshd-now-uses-socket-based-activation-ubuntu-22-10-and-later/30189)。

## WSL

選單勾 openssh-server，`chezmoi apply` 先寫 `/etc/ssh/sshd_config.d/50-wsl-port.conf`（`Port 2222`、`ListenAddress 127.0.0.1`），
再用 apt 裝。順序不能反：apt 一裝完就啟動 sshd，那時還沒這份設定會聽 22，跟 Windows 的 sshd 撞號，安裝失敗。
已經裝好之後改 port，`chezmoi apply` 會 daemon-reload 再重啟 `ssh.socket`。

這個 repo 部署的 `.wslconfig` 是 mirrored 網路模式（[`home/dot_wslconfig`](../../../home/dot_wslconfig)），
WSL 跟 Windows 共用 port，也共用 `127.0.0.1`。下面三條都從這裡來：

- **為什麼是 2222**（值在 [`home/.chezmoidata/openssh-server.yaml`](../../../home/.chezmoidata/openssh-server.yaml)，ssh config 的 `Host *-wsl` 也讀它）：同一台的 Windows 自己的 sshd 已經佔 22，WSL 也聽 22 會撞號。
- **為什麼只聽 127.0.0.1**：sshd 預設聽 `0.0.0.0`，mirrored 下等於開在 Windows 的網卡上，tailnet 上的別台直接連 `<Windows 主機>:2222` 就到 WSL 的 sshd
  （Ubuntu 預設還允許密碼登入）。只聽 `127.0.0.1` 之後，對外的入口只剩 Windows 的 22。
- **別台怎麼連**：`ssh <主機>-wsl`。ssh config 裡這個 Host 先跳到那台 Windows，再連它的 `127.0.0.1:2222`。
  不寫 `localhost`：Windows 會先把它解析成 `::1`，mirrored 不支援 `::1`，連過去會被直接關掉。

NAT 模式下這樣設行不行沒驗證過。

```bash
sudo systemctl start ssh.socket                 # 暫時開
sudo systemctl stop ssh.socket ssh.service      # 關（只停 ssh.service 的話，下一條連線又會把它叫起來）
sudo systemctl enable --now ssh.socket          # 常駐（裝好就是這樣）
systemctl status ssh.socket                     # 確認在跑
ss -ltn 'sport = :2222'                         # 確認在聽 127.0.0.1:2222
```

- **port 由 `ssh.socket` 決定**：Ubuntu 22.10 之後，systemd 開機或 daemon-reload 時讀 `sshd_config`（含 `sshd_config.d/`）
  產生 `ssh.socket` 的 port。手動改 port 後要 `sudo systemctl daemon-reload && sudo systemctl restart ssh.socket`，
  只重啟 `ssh.service` 不會換 port。
- WSL 閒置太久，整個 VM 可能會被關掉，sshd 常駐擋不了；連不上時先從 Windows 打 `wsl` 把它叫起來。

出處：[sshd now uses socket-based activation](https://discourse.ubuntu.com/t/sshd-now-uses-socket-based-activation-ubuntu-22-10-and-later/30189)、
[WSL〈Mirrored mode networking〉](https://learn.microsoft.com/en-us/windows/wsl/networking#mirrored-mode-networking)（「IPv6 localhost address ::1 is not supported」）。

## Linux（沒有 root）

沒有 sudo 也能用一般權限跑一支自己的 sshd，只是：只能登入成自己、port 要 ≥ 1024、host key 要自己產（系統那份只有 root 讀得到）。

```bash
mkdir -m 700 -p ~/.sshd
ssh-keygen -q -t ed25519 -N '' -f ~/.sshd/ssh_host_ed25519_key
cat > ~/.sshd/sshd_config <<EOF
Port 2222
HostKey $HOME/.sshd/ssh_host_ed25519_key
PidFile $HOME/.sshd/sshd.pid
PasswordAuthentication no
KbdInteractiveAuthentication no
EOF

/usr/sbin/sshd -t -f ~/.sshd/sshd_config        # 檢查設定
/usr/sbin/sshd -D -e -f ~/.sshd/sshd_config     # 前景跑、log 印在終端機；Ctrl+C 關
ss -ltn 'sport = :2222'                         # 另一個終端機確認在聽
```

- **sshd 要用絕對路徑叫**：打 `sshd` 會直接結束，印 `sshd requires execution with an absolute path`。
- **`-f` 一定要給**：預設讀 `/etc/ssh/sshd_config`，裡面的 host key 你讀不到。也可以在指令上用 `-h <host key>`、`-p <port>` 蓋掉。
- **公鑰所在的目錄不能讓別人寫**：sshd 會拒絕（log 印 `bad ownership or modes for directory`），用預設的 `~/.ssh/authorized_keys` 就好。
- 常駐（開機自己起）要管理員裝成系統服務；沒有的話就開在 tmux／herdr 的 pane 裡。

出處：[sshd(8)](https://man.openbsd.org/sshd)（`-D`、`-e`、`-f`、`-h`、`-p`、`-t`）、[sshd_config(5)](https://man.openbsd.org/sshd_config)。

## Termux

裝 openssh（`pkg install openssh`，chezmoi 的 Termux [基底](../../../GLOSSARY.md#裝機)已經含）後：

```bash
sshd                     # 開，聽 8022（非 root 綁不了 22）
pkill sshd               # 關
pgrep sshd               # 確認在跑
whoami                   # 連的那一方 ssh config 的 User，形如 u0_aXXX
logcat -s 'sshd:*'       # 連不上時看 log
```

- **不會自己開機啟動**，Termux 被關掉後要再跑一次。要常駐：從 F-Droid 裝 [Termux:Boot](https://github.com/termux/termux-boot)，
  打開一次 app，再建 `~/.termux/boot/start-sshd`：

  ```sh
  #!/data/data/com.termux/files/usr/bin/sh
  termux-wake-lock
  sshd
  ```

  Termux:Boot 要跟 Termux 本體同一個來源（同一把簽章）。
- 公鑰：`chezmoi apply` 會寫，見[authorized_keys 由公鑰清單決定](#authorized_keys-由公鑰清單決定)。

出處：[Termux Wiki〈Remote Access〉](https://wiki.termux.com/wiki/Remote_Access)、[termux-boot README](https://github.com/termux/termux-boot#how-to-use)。

## Windows

Windows 10 1809、Server 2019 以後內建的 OpenSSH Server。以下都在**系統管理員**的 PowerShell 跑：

```powershell
Get-WindowsCapability -Online | Where-Object Name -like 'OpenSSH*'   # 看裝了沒
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0       # 沒裝就裝（Server 2025 預設已裝）

Start-Service sshd                                    # 暫時開
Stop-Service sshd                                     # 關
Set-Service -Name sshd -StartupType 'Automatic'       # 常駐
Get-Service sshd                                      # 確認：Status 是 Running
Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP'     # 確認防火牆有放 22（安裝時自動建）
```

公鑰放哪、權限見[公鑰放哪、權限](#公鑰放哪權限)。

出處：[Get started with OpenSSH Server for Windows](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse)、
[Key-based authentication in OpenSSH for Windows](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)。

## macOS

1. 蘋果選單 → 系統設定 → 一般 → 共享，點「遠端登入」旁的資訊按鈕，打開「遠端登入」。
2. 允許取用的選單選「所有使用者」，或「只限這些使用者」再加帳號。
3. 確認：同一個畫面「遠端登入：開啟」下方會顯示要打的 `ssh <使用者>@<主機>`。

- 開了就常駐，重開機也在；關掉一樣在這裡。
- 聽 22，公鑰加進 `~/.ssh/authorized_keys`（OpenSSH 預設，見 [sshd(8)〈AUTHORIZED_KEYS FILE FORMAT〉](https://man.openbsd.org/sshd#AUTHORIZED_KEYS_FILE_FORMAT)）。

出處：[Apple 支援〈允許遠端電腦取用你的 Mac〉](https://support.apple.com/guide/mac-help/allow-a-remote-computer-to-access-your-mac-mchlp1066/mac)。
