"""A built game sent straight to the Wii U's SD card over the network, to the console's FTP server: ftpiiu, the Aroma plugin (enable it in
the plugin menu, L + D-Pad Down + Minus). It serves the SD card at /fs/vol/external01; older homebrew servers at /sd. The game goes into the
card's install folder, where WUP Installer GX2 finds it, and a copy there already is replaced only once the new one is all there."""
import ftplib
import os
import posixpath
import socket

ROOTS = ('/fs/vol/external01', '/sd')  # where an FTP server on the Wii U puts its SD card
TIMEOUT = 20


class SendError(Exception):
    """what to tell the player"""


def connect(host, port=21):
    """a logged-in connection to the console, and the folder its SD card is at"""
    try:
        ftp = ftplib.FTP(timeout=TIMEOUT)
        ftp.connect(host, port)
        ftp.login()  # ftpiiu takes anyone
    except (OSError, ftplib.Error, EOFError) as e:
        raise SendError(f'The Wii U at {host} didn\'t answer ({e}). Is it on, on the same network, with ftpiiu running?') from None
    for root in ROOTS:
        try:
            ftp.cwd(root)
            return ftp, root
        except ftplib.Error:
            continue
    ftp.close()
    raise SendError('The Wii U answered, but its SD card isn\'t there. Is a card in it?')


def check(host):
    """whether the console answers, as a sentence for the window"""
    ftp, root = connect(host)
    ftp.close()
    return f'The Wii U answers. Games go to {root}/install.'


def send(folder, host, progress=None, cancelled=None):
    """the WUP in folder to install/<its name> on the console's SD card; its path there"""
    files = []
    for top, _, names in os.walk(folder):
        for n in sorted(names):
            path = os.path.join(top, n)
            files.append((path, os.path.relpath(path, folder).replace(os.sep, '/'), os.path.getsize(path)))
    if not files:
        raise SendError('There is nothing to send.')
    total, done = sum(size for _, _, size in files) or 1, 0
    ftp, root = connect(host)
    name = os.path.basename(os.path.normpath(folder))
    install = posixpath.join(root, 'install')
    final, part = posixpath.join(install, name), posixpath.join(install, name + '.part')
    try:
        for d in (install, part):
            try:
                ftp.mkd(d)
            except ftplib.error_perm:
                pass  # there already
        made = {part}
        for path, rel, size in files:
            target = posixpath.join(part, rel)
            parent = posixpath.dirname(target)
            if parent not in made:
                for depth in range(len(part.split('/')), len(parent.split('/')) + 1):
                    d = '/'.join(parent.split('/')[:depth])
                    if d not in made:
                        try:
                            ftp.mkd(d)
                        except ftplib.error_perm:
                            pass
                        made.add(d)

            def sent(block, size=size):
                nonlocal done
                done += len(block)
                if cancelled and cancelled():
                    raise SendError('Stopped.')
                if progress:
                    progress(done * 100 // total)
            with open(path, 'rb') as f:
                ftp.storbinary('STOR ' + target, f, blocksize=256 * 1024, callback=sent)
        remove_tree(ftp, final)
        ftp.rename(part, final)
        return final
    except (OSError, ftplib.Error, EOFError, socket.timeout) as e:
        raise SendError(f'Sending stopped: {e}. The card keeps any copy it had; try again.') from None
    finally:
        try:
            ftp.quit()
        except (OSError, ftplib.Error, EOFError):
            ftp.close()


def remove_tree(ftp, path):
    """a folder on the console and all in it, if it's there"""
    try:
        entries = list(ftp.mlsd(path))
    except ftplib.Error:
        try:
            names = ftp.nlst(path)
        except ftplib.Error:
            return
        entries = []
        for n in names:
            base = posixpath.basename(n)
            if base in ('.', '..'):
                continue
            try:
                ftp.cwd(posixpath.join(path, base))
                entries.append((base, {'type': 'dir'}))
            except ftplib.Error:
                entries.append((base, {'type': 'file'}))
    for name, facts in entries:
        if name in ('.', '..'):
            continue
        child = posixpath.join(path, name)
        if facts.get('type') == 'dir':
            remove_tree(ftp, child)
        else:
            ftp.delete(child)
    try:
        ftp.rmd(path)
    except ftplib.Error:
        pass
