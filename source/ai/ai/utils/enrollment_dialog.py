"""Local Unicode-capable form, opened explicitly with R in the camera window."""

from ai.database.models import WebcamRegistrationRequest


def ask_enrollment(previous: dict) -> WebcamRegistrationRequest | None:
    import tkinter as tk
    from tkinter import ttk

    from pydantic import ValidationError

    root = tk.Tk()
    root.title("Đăng ký khuôn mặt từ webcam")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    content = ttk.Frame(root, padding=20)
    content.grid()
    ttk.Label(content, text="Đăng ký khuôn mặt", font=("Segoe UI", 15, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
    )
    ttk.Label(content, text="Chụp 5 ảnh khuôn mặt và lưu trên máy để nhận diện.\n"
              "Một mình trước camera, nhìn thẳng rồi xoay đầu nhẹ.").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(0, 12)
    )
    name = tk.StringVar(value=previous.get("name", ""))
    code = tk.StringVar(value=previous.get("student_code", ""))
    replace = tk.BooleanVar(value=False)
    for row, (label, variable) in enumerate((("Tên hiển thị", name), ("Mã định danh", code)), 2):
        ttk.Label(content, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        entry = ttk.Entry(content, textvariable=variable, width=30)
        entry.grid(row=row, column=1, pady=5)
        if row == 2:
            entry.focus_set()
    ttk.Checkbutton(content, text="Thay thế ảnh đã đăng ký cho mã này", variable=replace).grid(
        row=4, column=0, columnspan=2, sticky="w", pady=8
    )
    error = tk.StringVar()
    ttk.Label(content, textvariable=error, foreground="#b42318", wraplength=420).grid(
        row=5, column=0, columnspan=2, sticky="w"
    )
    result = []

    def submit():
        try:
            request = WebcamRegistrationRequest(name=name.get().strip(),
                                                student_code=code.get().strip(),
                                                replace_existing=replace.get())
        except ValidationError:
            error.set("Nhập tên và mã hợp lệ. Mã chỉ gồm chữ không dấu, số, dấu - hoặc _.")
            return
        result.append(request)
        root.destroy()

    ttk.Button(content, text="Hủy", command=root.destroy).grid(row=6, column=0, pady=(15, 0))
    ttk.Button(content, text="Bắt đầu chụp 5 ảnh", command=submit).grid(
        row=6, column=1, sticky="e", pady=(15, 0)
    )
    root.bind("<Return>", lambda event: submit())
    root.bind("<Escape>", lambda event: root.destroy())
    root.mainloop()
    return result[0] if result else None
