# 1. Prepare the server

At the end of this page you'll have a computer running Debian, with a place for your library and Docker
installed.

Commands go in a terminal on the server. `sudo` means "do this as administrator" and asks for your
password; nothing appears while you type it, which is normal.

## Install Debian

1. On another computer, download the Debian 13 "netinst" image from
   [debian.org](https://www.debian.org/distrib/netinst) (`amd64` for Intel and AMD processors, `arm64` for ARM) and write it to a USB stick with
   [balenaEtcher](https://etcher.balena.io/).
2. Start the server from the USB stick and follow the installer. **It erases the drive you install
   to**, so check that you picked the right one. When asked about partitions, choose to use the entire disk
   with **all files in one partition**. Otherwise the space is split up, and one part can fill while
   another sits empty.
3. **Leave the root password empty** when asked. Your own user then gets `sudo`.
4. On the software screen, tick **SSH server** and **standard system utilities**. Untick the desktop
   options; you won't need a screen after this.

Using Ubuntu Server instead? Tick "Install OpenSSH server". On the storage summary screen, check the size
of `ubuntu-lv`: Ubuntu often gives it only part of the drive, so edit it to use all the space. The rest is
the same except where noted.

## Find its address and connect

On the server, run:

```bash
hostname -I
```

The first number, something like `192.168.1.50`, is the server's address. The guide calls it
**YOUR-SERVER-IP**.

Give it a permanent address so it doesn't change later: in your router's settings, look for "DHCP
reservation" or "address reservation" and reserve this one.

You can now work from your normal computer. Open a terminal (on Windows, PowerShell) and run:

```bash
ssh yourname@YOUR-SERVER-IP
```

Then install a few basics:

```bash
sudo apt update && sudo apt install -y git curl
```

## Choose where the library goes

The library is the folder `/mnt/media`. The guide uses that name whichever way you store it.

| You have | Do this |
|---|---|
| One drive for everything | [Use the same drive](#use-the-same-drive), then go to [Install Docker](#install-docker) |
| A separate drive for the library | [Use a separate drive](#use-a-separate-drive) |
| Several drives you want to join | [Use a separate drive](#use-a-separate-drive), with option B |

You can start with one drive and [add another later](maintenance.md#moving-the-library-to-another-drive).

### Use the same drive

Make the folder, and you're done:

```bash
sudo mkdir -p /mnt/media
sudo chown "$USER": /mnt/media
```

**Check:** `df -h /mnt/media` shows how much space you have. Downloads, app settings and the library all share
it, so keep an eye on it: if it fills up, every app stops.

### Use a separate drive

It can be a hard drive or an SSD, inside the computer or connected by USB.

#### Find the drive

Connect it and run:

```bash
lsblk -o NAME,SIZE,MODEL,FSTYPE,MOUNTPOINTS
```

Recognise it by its size and model. Below it is called `sdX`; use the real name, such as `sdb` or `nvme1n1`.
The system drive is the one with `/` in the last column. **Never use that one.**

#### Option A: one drive

> **This erases the drive.** Check the name twice.

```bash
sudo mkfs.ext4 -L media /dev/sdX
```

#### Option B: several drives as one (RAID)

RAID joins drives of the same size and keeps working if one fails. With three or more drives, use level 5:
you lose one drive's worth of space. With two, use level 1: they hold the same files, so you get the space of
one. It is not a backup: it doesn't protect you from deleting things by mistake.

> **This erases all of the drives.** List exactly the ones you mean. The example is for four. For two,
> use `--level=1 --raid-devices=2` and list two.

```bash
sudo apt install -y mdadm
sudo mdadm --create /dev/md0 --level=5 --raid-devices=4 /dev/sdW /dev/sdX /dev/sdY /dev/sdZ
sudo mkfs.ext4 -L media /dev/md0
sudo mdadm --detail --scan | sudo tee -a /etc/mdadm/mdadm.conf
sudo update-initramfs -u
```

The drives sync in the background for many hours. You can carry on meanwhile; `cat /proc/mdstat`
shows progress. If the drives are in a USB enclosure, turn off its sleep setting, or a drive that dozes
off may be treated as failed.

#### Make it available at every start

```bash
sudo mkdir -p /mnt/media
echo 'LABEL=media /mnt/media ext4 defaults,nofail,x-systemd.before=docker.service 0 2' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload
sudo mount -a
sudo chown "$USER": /mnt/media
```

**Check:** `df -h /mnt/media` should show the size of your library drive. If it shows the size of your
system drive, the library isn't attached; fix that before going on.

**If your system drive is small** (under about 250 GB), let downloads land on the library drive too. This
makes `~/downloads` a link to a folder there, so the rest of the guide works as written:

```bash
mkdir /mnt/media/downloads
ln -s /mnt/media/downloads ~/downloads
```

## Install Docker

Docker runs each app in its own sealed box, called a container. These are the steps from
[Docker's own guide](https://docs.docker.com/engine/install/debian/). On Ubuntu, use
[the Ubuntu page](https://docs.docker.com/engine/install/ubuntu/) instead.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

The last line lets you use Docker without `sudo`. Log out (`exit`) and connect again for it to work.

**Check:** `docker run --rm hello-world` should print "Hello from Docker!".

## Check for a graphics chip

```bash
ls /dev/dri
```

- **You see `renderD128`:** Plex may be able to use it. There is nothing to do.
- **The folder exists without `renderD128`:** Plex will run, but can't use the chip. There is nothing to do.
- **"No such file or directory":** remember this for the next step, where you set `GRAPHICS_DEVICE=/dev/null` in
  `.env`. Without that, Plex won't start.

Next: **[Install the apps](2-install-the-apps.md)**
