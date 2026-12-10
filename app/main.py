from fastapi import FastAPI

app = FastAPI(title="Night Watch")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
