from fastapi import FastAPI, HTTPException, Depends, Response
from typing import Optional, List
from pydantic import BaseModel,field_validator
from sqlalchemy import Column, Integer, String, create_engine, DateTime, Date
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from datetime import datetime, date

DATABASE_URL = "sqlite:///./task.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autoflush=False, autocommit=False, bind=engine)
Base = declarative_base()

priority_lst = ["low", "medium", "high"]
status_lst = ["pending", "in_progress", "completed"]

app = FastAPI()


@app.get("/")
async def root():
    return {"message": "root"}


class TaskDB(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, nullable=False, index=True)
    title = Column(String(100), nullable=False)
    description = Column(String(255))
    priority = Column(String(6), nullable=False)
    status = Column(String, nullable=False, default="pending")
    due_date = Column(Date, nullable=False)
    completed_at = Column(DateTime)


Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class create_task(BaseModel):
    title: str
    description: Optional[str] = None
    priority: str
    status: Optional[str] = "pending"
    due_date: date
    completed_at: Optional[datetime] = None


class response_task(BaseModel):
    id: int
    title: str
    description: Optional[str]
    priority: str
    status: str
    due_date: date
    completed_at: Optional[datetime]


class task_update(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    due_date: Optional[date] = None
    completed_at: Optional[datetime] = None


@app.post("/api/tasks", response_model=response_task)
def create_task(task: create_task, db: Session = Depends(get_db)):
    err_lst = []
    flag = True
    today = date.today()

    if task.due_date < today:
        flag = False
        err_lst.append("due_date must be current or future")

    if task.priority not in priority_lst:
        flag = False
        err_lst.append("priority must be low, medium, or high")

    if task.priority == "high":
        global_high_priority_count = db.query(TaskDB).filter(TaskDB.priority == "high").count()
        if global_high_priority_count >= 5:
            raise HTTPException(status_code=400,detail={"message":"High priority tasks count reached maximum"})

    if task.status not in status_lst:
        flag = False
        err_lst.append("status must be pending, in_progress, or completed")

    if not flag:
        raise HTTPException(status_code=422, detail={"message": err_lst})

    completed_at = None
    if task.status == "completed":
        completed_at = datetime.now()

    db_task = TaskDB(
        title=task.title,
        description=task.description,
        priority=task.priority,
        status=task.status,
        due_date=task.due_date,
        completed_at=completed_at,
    )

    db.add(db_task)
    db.commit()
    db.refresh(db_task)

    return db_task


@app.get("/api/tasks/", response_model=List[response_task])
def get_all(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    overdue: Optional[bool] = False,
    page: int = 1,
    limit: int = 10,
    db: Session = Depends(get_db),
):
    query = db.query(TaskDB)

    if status is not None:
        query = query.filter(TaskDB.status == status)

    if priority is not None:
        query = query.filter(TaskDB.priority == priority)

    if overdue:
        today = date.today()
        query = query.filter(
            TaskDB.due_date < today,
            TaskDB.status != "completed"
        )

    tasks = query.offset((page - 1) * limit).limit(limit).all()

    return tasks
class stats(BaseModel):
    total: int = 0
    pending: int = 0
    in_progress: int = 0
    completed: int = 0
    overdue: int = 0
    high_priority_pending: int = 0


@app.get("/api/tasks/stats", response_model=stats)
def stats(db: Session = Depends(get_db)):
    today = date.today()

    total = db.query(TaskDB).count()
    pending = db.query(TaskDB).filter(TaskDB.status == "pending").count()
    inprog = db.query(TaskDB).filter(TaskDB.status == "in_progress").count()
    comp = db.query(TaskDB).filter(TaskDB.status == "completed").count()
    overdue = db.query(TaskDB).filter(
        TaskDB.due_date < today,
        TaskDB.status != "completed"
    ).count()
    high = db.query(TaskDB).filter(
        TaskDB.priority == "high",
        TaskDB.status == "pending"
    ).count()

    return {
        "total":total,
        "pending":pending,
        "in_progress":inprog,
        "completed":comp,
        "overdue":overdue,
        "high_priority_pending":high
    }




@app.get("/api/tasks/{task_id}", response_model=response_task)
def get_spec_task(task_id: int, db: Session = Depends(get_db)):
    task = db.query(TaskDB).filter(TaskDB.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail={"message": "No such task with title id found"})
    return task

@app.get("/api/tasks/like", response_model=List[response_task])
def search_tasks(
    key: Optional[str] = None, 
    start: Optional[str] = None, 
    end: Optional[str] = None, 
    search: Optional[str] = None, 
    db: Session = Depends(get_db)
):
    query = db.query(TaskDB)

    if start:
        return query.filter(TaskDB.title.ilike(f"{start}%")).all()

    if end:
        return query.filter(TaskDB.title.ilike(f"%{end}")).all()

    if search:
        return query.filter(
            TaskDB.title.ilike(f"%{search}%") & 
            TaskDB.description.ilike(f"%{search}%")
        ).all()

    if key:
        return query.filter(TaskDB.title.ilike(f"%{key}%")).all()
    
    return []
@app.put("/api/tasks/{task_id}", response_model=response_task)
def update_task(task_id: int, task: task_update, db: Session = Depends(get_db)):

    task_toup = db.query(TaskDB).filter(TaskDB.id == task_id).first()

    if task_toup is None:
        raise HTTPException(status_code=404, detail={"message": "No such task"})

    if task.priority is not None:
        if task.priority not in priority_lst:
            raise HTTPException(
                status_code=400,
                detail={"message": "Wrong priority state provided"}
            )

        if task.priority == "high" and task_toup.priority != "high":
            global_high_priority_count = db.query(TaskDB).filter(TaskDB.priority == "high").count()
            if global_high_priority_count >= 5:
                raise HTTPException(status_code=400,detail={"message:":"High priority tasks count reached maximum"})

        task_toup.priority = task.priority

    if task.status is not None:
        if task.status not in status_lst:
            raise HTTPException(
                status_code=400,
                detail={"message": "Wrong status state provided"}
            )

        current_status = task_toup.status

        if check_cred(current_status, task.status):
            task_toup.status = task.status
        else:
            raise HTTPException(
                status_code=400,
                detail={"message": "Invalid status transition"}
            )

    if task_toup.status == "completed":
        task_toup.completed_at = datetime.now()
    else:
        task_toup.completed_at = None

    if task.title is not None:
        task_toup.title = task.title

    if task.description is not None:
        task_toup.description = task.description

    if task.due_date is not None:
        task_toup.due_date = task.due_date

    db.commit()
    db.refresh(task_toup)

    return task_toup


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db)):
    task_todelete = db.query(TaskDB).filter(TaskDB.id == task_id).first()

    if task_todelete is None:
        raise HTTPException(status_code=404, detail={"message": "No such task found"})

    db.delete(task_todelete)
    db.commit()

    return Response(status_code=204)


def check_cred(current, future):
    if future not in status_lst:
        return False

    current_ind = status_lst.index(current)
    future_ind = status_lst.index(future)

    if current_ind == 2:
        return False
    if current_ind == 0 and future_ind == 2:
        return False
    if current_ind > future_ind:
        return False

    return True


class StatusUpdate(BaseModel):
    status: str


@app.patch("/api/tasks/update-status/{task_id}", response_model=response_task)
def update_status(task_id: int, status_update: StatusUpdate, db: Session = Depends(get_db)):
    status = status_update.status

    if status not in status_lst:
        raise HTTPException(
            status_code=400,
            detail={"message": "Wrong status state provided"}
        )

    task_toup = db.query(TaskDB).filter(TaskDB.id == task_id).first()

    if task_toup is None:
        raise HTTPException(
            status_code=404,
            detail={"message": "No such task found"}
        )

    current_status = task_toup.status

    if check_cred(current_status, status):
        task_toup.status = status
    else:
        raise HTTPException(
            status_code=400,
            detail={"message": "Invalid status transition"}
        )

    if task_toup.status == "completed":
        task_toup.completed_at = datetime.now()
    else:
        task_toup.completed_at = None

    db.commit()
    db.refresh(task_toup)

    return task_toup
