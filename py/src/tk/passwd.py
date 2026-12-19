import argparse

import tkinter as tk
from tkinter import ttk

from bbsengine6 import database
from bbsengine6 import io as ttyio
from bbsengine6.member import lib as memberlib


class App(tk.Tk):
    def __init__(self, args):
        super().__init__()

        self.args = args

        self.title("Change Password")
        # UI options
        paddings = {"padx": 5, "pady": 5}
        entry_font = {"font": ("monospace", 11)}

        # configure the grid
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=3)

        self.username = tk.StringVar()
        self.new_password = tk.StringVar()
        self.old_password = tk.StringVar()
        self.repeat_password = tk.StringVar()

        # username
        self.username_label = ttk.Label(self, text="Username:")
        self.username_label.grid(column=0, row=0, sticky=tk.W, **paddings)

        self.username_entry = ttk.Entry(self, textvariable=self.username, **entry_font)
        self.username_entry.grid(column=1, row=0, sticky=tk.E, **paddings)
        self.username_entry.delete(0, tk.END)
        self.pool = database.getpool(args)
        current_login = memberlib.getcurrentmoniker(args, pool=self.pool)
        if isinstance(current_login, str):
            self.username_entry.insert(0, current_login)

        # Require the old password for every account; never trust a GUI flag
        # to authorize changing another member's credentials.
        self.sysop = False

        row = 1
        # old_password
        if self.sysop is False:
            self.old_password_label = ttk.Label(self, text="Old Password:")
            self.old_password_label.grid(column=0, row=row, sticky=tk.W, **paddings)

            self.old_password_entry = ttk.Entry(
                self, textvariable=self.old_password, show="*", **entry_font
            )
            self.old_password_entry.grid(column=1, row=row, sticky=tk.E, **paddings)

            if isinstance(current_login, str) and current_login:
                self.username_entry.config(state="disabled")

            row += 1

        self.new_password_label = ttk.Label(self, text="New Password:")
        self.new_password_label.grid(column=0, row=row, sticky=tk.W, **paddings)

        self.new_password_entry = ttk.Entry(
            self, textvariable=self.new_password, show="*", **entry_font
        )
        self.new_password_entry.grid(column=1, row=row, sticky=tk.E, **paddings)

        row += 1
        self.repeat_password_label = ttk.Label(self, text="Repeat Password:")
        self.repeat_password_label.grid(column=0, row=row, sticky=tk.W, **paddings)

        self.repeat_password_entry = ttk.Entry(
            self, textvariable=self.repeat_password, show="*", **entry_font
        )
        self.repeat_password_entry.grid(column=1, row=row, sticky=tk.E, **paddings)

        row += 1

        # change button
        self.change_button = ttk.Button(
            self, text="change password", command=self.change
        )
        self.change_button.grid(column=1, row=row, sticky=tk.E, **paddings)

        # configure style
        self.style = ttk.Style(self)
        self.style.configure("TLabel", font=("Helvetica", 11))
        self.style.configure("TButton", font=("Helvetica", 11))

    def change(self):
        username = self.username.get()
        new_password = self.new_password.get()
        old_password = self.old_password.get()
        repeat_password = self.repeat_password.get()

        if not isinstance(username, str) or not username or len(username) > 128:
            ttyio.echo("enter a valid moniker", level="error")
            return

        self.repeat_password_entry.delete(0, tk.END)
        self.new_password_entry.delete(0, tk.END)
        if self.sysop is False:
            self.old_password_entry.delete(0, tk.END)
        self.repeat_password_entry.delete(0, tk.END)

        if self.sysop is False:
            if memberlib.checkpassword(self.args, old_password, username, pool=self.pool) is not True:
                ttyio.echo("password mismatch (oldpassword)", level="error")
                return

        if new_password != repeat_password:
            ttyio.echo("enter your new password twice", level="error")  # dialog box?
            return

        ttyio.echo(f"username={username!r}", level="debug")
        ttyio.echo("passwd: new password accepted (value not logged)", level="debug")
        account = memberlib.getbymoniker(self.args, username, pool=self.pool)
        if not isinstance(account, dict):
            ttyio.echo("you do not exist! go away!", level="error")
            return

        if not new_password:
            ttyio.echo("empty passwords are not allowed", level="error")
            return

        if memberlib.setpassword(self.args, new_password, username, pool=self.pool) is not True:
            ttyio.echo("password could not be changed", level="error")
            return
        ttyio.echo("password changed", level="info")

    def close(self, e):
        self.destroy()


def buildargs(args=None, **kw):
    parser = argparse.ArgumentParser("tkpasswd")
    parser.add_argument("--verbose", action="store_true", dest="verbose")
    parser.add_argument("--debug", action="store_true", dest="debug")

    defaults = {
        "databasename": "zoid6",
        "databasehost": "localhost",
        "databaseuser": None,
        "databaseport": 5432,
        "databasepassword": None,
    }
    database.buildargs(parser, defaults)

    return parser


if __name__ == "__main__":
    parser = buildargs()
    args = parser.parse_args()

    app = App(args)
    app.bind("<Escape>", lambda e: app.close(e))
    app.mainloop()
