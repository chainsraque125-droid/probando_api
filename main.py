from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def root():
    return {"message":"Hola mundo... "}

@app.get("/usuario/{cargo}/{id}")
async def read_item(cargo, id):
    return {"id": id,
            "cargo": cargo}

@app.post("/usuario/{cargo}/{id}")
async def read_item(cargo, id, body: dict):
    return {"id": id,
            "cargo": cargo,
            "body": body}