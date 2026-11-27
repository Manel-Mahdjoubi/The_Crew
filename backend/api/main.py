"""
FastAPI application. Run from the repository root:

    uvicorn backend.api.main:app --reload

Interactive documentation: http://localhost:8000/docs
"""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import CORS_ORIGINS, PROCESSED_DIR
from .routes import alerts, anomalies, dashboard, forecast, incidents, merchants, meta, transactions
from .store import load_store

# Each area of the API is one router module. A model output (anomalies,
# incidents, forecast) is added as a new module in backend/api/routes/ and
# appended here; see backend/api/README.md, "Adding a model output".
ROUTERS = [meta.router, dashboard.router, merchants.router, transactions.router, anomalies.router,
           incidents.router, forecast.router, alerts.router]


def create_app(processed_dir=PROCESSED_DIR) -> FastAPI:
    app = FastAPI(
        title="SATIM Payment Anomaly Intelligence API",
        version="1.0.0",
        description="Read-only API over the cleaned SATIM datasets. No card data is ever returned.",
    )
    app.state.store = load_store(processed_dir)
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])

    @app.exception_handler(RequestValidationError)
    async def bad_request(_, exc: RequestValidationError):
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
        return JSONResponse(status_code=400, content={"detail": problems})

    for router in ROUTERS:
        app.include_router(router)
    return app


app = create_app()
