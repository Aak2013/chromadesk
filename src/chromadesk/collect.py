import os
import chromadesk as cd

paths = [
    os.path.join(os.path.expanduser("~"), "Desktop"),
    os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop"),
    r"C:\Users\Public\Desktop",
]
print(paths)

def scan():
    files: set[str] = set()
    for root in paths:
        if not os.path.isdir(root):
            cd.log.info(f"Skip {root}, not found")
            continue
        cd.log.info(f"-- {root} --")
        with os.scandir(root) as it:
            for entry in it:
                if entry.is_file() and os.path.splitext(entry.path)[1].lower() == ".lnk":
                    cd.log.info(entry.path)
                    files.add(entry.path)
    return files