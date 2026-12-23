"""Start the platform:  .venv/bin/python run.py   then open http://127.0.0.1:8100"""
import argparse

import uvicorn

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8100)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=p.parse_args().port)
