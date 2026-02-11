"""
API routes for User service.

Defines all **async** HTTP endpoints for user and employee operations.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

import sys
sys.path.append("../../../shared")
from common.database import get_async_db
from common.schemas import HealthResponse
from common.exceptions import NotFoundError, ConflictError

from ..schemas import (
    UserCreate, UserUpdate, UserResponse, UserListResponse,
    EmployeeCreate, EmployeeUpdate, EmployeeResponse,
    UserWithEmployeeResponse, EmployeeWithUserResponse,
    CompanyCreate, CompanyUpdate, CompanyResponse
)
from ..crud import (
    get_user, get_user_by_email, get_users, create_user,
    update_user, delete_user, get_employee, get_employee_by_user_id,
    get_employees_by_owner, create_employee, update_employee,
    get_company, create_company, update_company
)
from ..models.user import UserRole

from datetime import datetime

# Create router with prefix
router = APIRouter(prefix="/api/v1", tags=["users"])


# ==============================================================================
# Health Check
# ==============================================================================

@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns service health status for monitoring and load balancers.
    """
    return HealthResponse(
        status="healthy",
        service="user-service",
        version="1.0.0",
        timestamp=datetime.utcnow()
    )


# ==============================================================================
# User Endpoints
# ==============================================================================

@router.get("/users", response_model=UserListResponse)
async def list_users(
    skip: int = Query(0, ge=0, description="Number of records to skip"),
    limit: int = Query(100, ge=1, le=1000, description="Max records to return"),
    owner_id: Optional[int] = Query(None, description="Filter by owner ID"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    role: Optional[UserRole] = Query(None, description="Filter by role"),
    db: AsyncSession = Depends(get_async_db),
) -> UserListResponse:
    """
    List users with optional filtering and pagination.

    Args:
        skip: Pagination offset
        limit: Maximum results per page
        owner_id: Filter employees by owner
        is_active: Filter by active/inactive status
        role: Filter by user role
        db: Async database session

    Returns:
        UserListResponse: Paginated list of users
    """
    users, total = await get_users(
        db,
        skip=skip,
        limit=limit,
        owner_id=owner_id,
        is_active=is_active,
        role=role,
    )

    pages = (total + limit - 1) // limit if limit > 0 else 0
    page = (skip // limit) + 1 if limit > 0 else 1

    return UserListResponse(
        items=[UserResponse.model_validate(u) for u in users],
        total=total,
        page=page,
        per_page=limit,
        pages=pages,
    )


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_new_user(
    user_data: UserCreate,
    db: AsyncSession = Depends(get_async_db),
) -> UserResponse:
    """
    Create a new user.

    Args:
        user_data: User creation payload
        db: Async database session

    Returns:
        UserResponse: Created user data

    Raises:
        HTTPException: 409 if email already exists
    """
    existing_user = await get_user_by_email(db, user_data.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with this email already exists",
        )

    user = await create_user(db, user_data)
    return UserResponse.model_validate(user)


@router.get("/users/{user_id}", response_model=UserWithEmployeeResponse)
async def get_user_by_id(
    user_id: int,
    db: AsyncSession = Depends(get_async_db),
) -> UserWithEmployeeResponse:
    """
    Get a specific user by ID.

    Args:
        user_id: User's primary key
        db: Async database session

    Returns:
        UserWithEmployeeResponse: User data with employee details if available

    Raises:
        HTTPException: 404 if user not found
    """
    user = await get_user(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    employee = await get_employee_by_user_id(db, user_id)

    # Build from base response to avoid lazy-loading relationships
    base = UserResponse.model_validate(user)
    response = UserWithEmployeeResponse(**base.model_dump())
    if employee:
        response.employee_details = EmployeeResponse.model_validate(employee)

    return response


@router.put("/users/{user_id}", response_model=UserResponse)
async def update_existing_user(
    user_id: int,
    user_data: UserUpdate,
    db: AsyncSession = Depends(get_async_db),
) -> UserResponse:
    """
    Update a user's information.

    Args:
        user_id: User's primary key
        user_data: Fields to update
        db: Async database session

    Returns:
        UserResponse: Updated user data

    Raises:
        HTTPException: 404 if user not found, 409 if email conflict
    """
    if user_data.email:
        existing = await get_user_by_email(db, user_data.email)
        if existing and existing.id != user_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already in use",
            )

    user = await update_user(db, user_id, user_data)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    return UserResponse.model_validate(user)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_existing_user(
    user_id: int,
    db: AsyncSession = Depends(get_async_db),
) -> None:
    """
    Delete (deactivate) a user.

    Args:
        user_id: User's primary key
        db: Async database session

    Raises:
        HTTPException: 404 if user not found
    """
    success = await delete_user(db, user_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )


# ==============================================================================
# Employee Endpoints
# ==============================================================================

@router.post("/employees", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
async def create_employee_details(
    employee_data: EmployeeCreate,
    db: AsyncSession = Depends(get_async_db),
) -> EmployeeResponse:
    """
    Create employee details for a user.

    Args:
        employee_data: Employee creation payload
        db: Async database session

    Returns:
        EmployeeResponse: Created employee data

    Raises:
        HTTPException: 404 if user not found, 409 if already has employee details
    """
    user = await get_user(db, employee_data.user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    existing = await get_employee_by_user_id(db, employee_data.user_id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Employee details already exist for this user",
        )

    employee = await create_employee(db, employee_data)
    return EmployeeResponse.model_validate(employee)


@router.get("/employees/{employee_id}", response_model=EmployeeResponse)
async def get_employee_details(
    employee_id: int,
    db: AsyncSession = Depends(get_async_db),
) -> EmployeeResponse:
    """
    Get employee details by ID.

    Args:
        employee_id: Employee's primary key
        db: Async database session

    Returns:
        EmployeeResponse: Employee data

    Raises:
        HTTPException: 404 if employee not found
    """
    employee = await get_employee(db, employee_id)
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found",
        )

    return EmployeeResponse.model_validate(employee)


@router.put("/employees/{employee_id}", response_model=EmployeeResponse)
async def update_employee_details(
    employee_id: int,
    employee_data: EmployeeUpdate,
    db: AsyncSession = Depends(get_async_db),
) -> EmployeeResponse:
    """
    Update employee details.

    Args:
        employee_id: Employee's primary key
        employee_data: Fields to update
        db: Async database session

    Returns:
        EmployeeResponse: Updated employee data

    Raises:
        HTTPException: 404 if employee not found
    """
    employee = await update_employee(db, employee_id, employee_data)
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found",
        )

    return EmployeeResponse.model_validate(employee)


@router.get("/users/{user_id}/employees", response_model=list[EmployeeWithUserResponse])
async def list_user_employees(
    user_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_async_db),
) -> list[EmployeeWithUserResponse]:
    """
    List all employees under a specific owner with user information.

    Args:
        user_id: Owner's user ID
        skip: Pagination offset
        limit: Maximum results
        db: Async database session

    Returns:
        list[EmployeeWithUserResponse]: List of employees with associated user data
    """
    employees, _ = await get_employees_by_owner(db, user_id, skip, limit)
    
    # Build enriched response with user data
    return [
        EmployeeWithUserResponse(
            **EmployeeResponse.model_validate(e).model_dump(),
            first_name=e.user.first_name,
            last_name=e.user.last_name,
            email=e.user.email,
        )
        for e in employees
    ]


# ==============================================================================
# Company Endpoints
# ==============================================================================

@router.post("/companies", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
async def create_new_company(
    company_data: CompanyCreate,
    db: AsyncSession = Depends(get_async_db),
) -> CompanyResponse:
    """
    Create a new company.

    Args:
        company_data: Company creation payload
        db: Async database session

    Returns:
        CompanyResponse: Created company data
    """
    company = await create_company(db, company_data)
    return CompanyResponse.model_validate(company)


@router.get("/companies/{company_id}", response_model=CompanyResponse)
async def get_company_by_id(
    company_id: int,
    db: AsyncSession = Depends(get_async_db),
) -> CompanyResponse:
    """
    Get a specific company by ID.

    Args:
        company_id: Company's primary key
        db: Async database session

    Returns:
        CompanyResponse: Company data

    Raises:
        HTTPException: 404 if company not found
    """
    company = await get_company(db, company_id)
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        )
    return CompanyResponse.model_validate(company)


@router.put("/companies/{company_id}", response_model=CompanyResponse)
async def update_existing_company(
    company_id: int,
    company_data: CompanyUpdate,
    db: AsyncSession = Depends(get_async_db),
) -> CompanyResponse:
    """
    Update a company's information.

    Args:
        company_id: Company's primary key
        company_data: Fields to update
        db: Async database session

    Returns:
        CompanyResponse: Updated company data

    Raises:
        HTTPException: 404 if company not found
    """
    company = await update_company(db, company_id, company_data)
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        )
    return CompanyResponse.model_validate(company)


# ==============================================================================
# Internal Endpoints (service-to-service only)
# ==============================================================================

from pydantic import BaseModel

class AuthenticateRequest(BaseModel):
    """Internal request body for credential verification."""
    email: str
    password: str

class AuthenticateResponse(BaseModel):
    """Internal response for credential verification."""
    authenticated: bool
    user_id: int | None = None
    email: str | None = None
    role: str | None = None
    owner_id: int | None = None
    company_id: int | None = None
    is_active: bool | None = None


@router.post("/internal/authenticate", response_model=AuthenticateResponse)
async def internal_authenticate(
    body: AuthenticateRequest,
    db: AsyncSession = Depends(get_async_db),
) -> AuthenticateResponse:
    """
    Internal endpoint for auth-service to verify credentials.

    This is NOT exposed to end users — only called service-to-service
    by the auth-service during login.

    Args:
        body: Email and plain-text password.
        db: Async database session.

    Returns:
        AuthenticateResponse with ``authenticated=True`` and user info,
        or ``authenticated=False`` on failure.
    """
    from ..crud import authenticate_user

    user = await authenticate_user(db, body.email, body.password)
    if not user:
        return AuthenticateResponse(authenticated=False)

    return AuthenticateResponse(
        authenticated=True,
        user_id=user.id,
        email=user.email,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
        owner_id=user.owner_id if user.owner_id else user.id,
        company_id=user.company_id,
        is_active=user.is_active,
    )
