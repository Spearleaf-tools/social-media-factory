"""The review page: one brand's posts on one local page, to approve, change or turn down.

    store.py    the rules and the file handling (no web server in it, so export can share it)
    server.py   the local web server: create_app(brand, batch_paths) and serve(...)
    board.py    the board: everything the brand is making, read from each tool's own record
    static/     the two pages, each one self-contained file (index.html the review, board.html the board)

Nothing in this package sends anything anywhere. It reads and writes batch files on this computer,
and the board records a person's yes or no on a script idea through the scripts tool.
"""
