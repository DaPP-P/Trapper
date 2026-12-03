"""Start Luna Core:  python -m core   (from the project folder)"""

import uvicorn

from core import settings


if __name__ == "__main__":
    print(f"Luna Core: http://{settings.HOST}:{settings.PORT}")
    uvicorn.run("core.app:app", host=settings.HOST, port=settings.PORT)
