"""复用审阅工作进程的初稿共享和批量生成协议。"""
from . import howmany_review
from .review_worker import ADAPTERS, main

if __name__ == "__main__":
    ADAPTERS[howmany_review.PAPER] = howmany_review
    main()
