"""GET /api/transactions: paged transaction records. No card data."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..filters import Filters, common_filters, get_store
from ..schemas import Transaction, TransactionPage
from ..serialize import page, records
from ..store import STATUSES, DataStore

router = APIRouter(prefix="/api", tags=["transactions"])

FIELDS = list(Transaction.model_fields)


@router.get("/transactions", response_model=TransactionPage, summary="Transaction records (paged)")
def list_transactions(
    filters: Filters = Depends(common_filters),
    store: DataStore = Depends(get_store),
    status: str | None = Query(None, description="Accepted, Declined, Cancelled or Refunded"),
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
    order: Literal["asc", "desc"] = Query("desc", description="By transaction_date"),
):
    if status and status not in STATUSES:
        raise HTTPException(status_code=400, detail=f"unknown status '{status}'; see GET /api/filters")
    tx = filters.transactions(store.transactions)
    if status:
        tx = tx[tx["transaction_status"] == status]
    if order == "desc":
        tx = tx.iloc[::-1]
    return page(records(tx.iloc[offset: offset + limit], FIELDS), len(tx), limit, offset)
