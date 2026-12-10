"""Start Trapper, Luna's server:  python -m core   (from the project folder)"""

import uvicorn

from core import settings


if __name__ == "__main__":
    print(f"{settings.SERVER_NAME} ({settings.ASSISTANT_NAME}'s server): http://{settings.HOST}:{settings.PORT}")
    uvicorn.run("core.app:app", host=settings.HOST, port=settings.PORT)
