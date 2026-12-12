import os

from PIL import Image

MAX_BYTES = 10 * 1024 * 1024  # shortcut: one limit for every upload; raise per-type if courses need bigger files

IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
# Allow-list, not deny-list: coursework is documents, images, archives and source files.
FILE_EXT = IMAGE_EXT | {
    '.pdf', '.doc', '.docx', '.odt', '.rtf', '.txt', '.md', '.ppt', '.pptx', '.xls', '.xlsx', '.csv',
    '.zip', '.7z', '.rar', '.tar', '.gz',
    '.py', '.ipynb', '.java', '.c', '.h', '.cpp', '.cs', '.js', '.ts', '.html', '.css', '.sql', '.json', '.xml',
}


def upload_problem(f, allowed=FILE_EXT):
    """Returns a message if the uploaded file must be refused, else None."""
    ext = os.path.splitext(f.name)[1].lower()
    if ext not in allowed:
        return f'Files of type "{ext or "unknown"}" are not allowed.'
    if f.size > MAX_BYTES:
        return f'File is too large (limit {MAX_BYTES // (1024 * 1024)} MB).'
    return None


def image_problem(f):
    problem = upload_problem(f, IMAGE_EXT)
    if problem:
        return problem
    try:
        Image.open(f).verify()
    except Exception:
        return 'That file is not a valid image.'
    finally:
        f.seek(0)
    return None
