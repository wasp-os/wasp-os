def mount_romfs():
    """Mount the ROMFS image, which holds the wasp.toml apps, at /rom.

    Only an image built for this firmware is used: the apps in another may
    not match the frozen code they import. An erased or half written image
    is not mounted at all.
    """
    import vfs
    from version import VERSION
    try:
        vfs.mount(vfs.VfsRom(vfs.rom_ioctl(2, 0)), '/rom')
    except Exception:
        return False
    try:
        with open('/rom/VERSION') as f:
            ok = f.read() == VERSION
    except OSError:
        ok = False
    if ok:
        # After the frozen modules, before /flash: see boot.py
        sys.path.insert(1, '/rom')
    else:
        vfs.umount('/rom')
    return ok
