"""
Web Text Extractor — 桌面版入口
纯 tkinter 构建 GUI（深色主题，Tokyo Night 配色）
"""

import os
import sys
import re
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import threading

# ============================================================
# 深色主题配色
# ============================================================
BG = '#1a1b26'
SURFACE = '#24283b'
SURFACE2 = '#2f3345'
BORDER = '#3b3f57'
TEXT = '#c0caf5'
TEXT_DIM = '#565f89'
ACCENT = '#7aa2f7'
GREEN = '#9ece6a'
ORANGE = '#e0af68'
RED = '#f7768e'

# ============================================================
# 全局 ttk 样式
# ============================================================
def apply_theme():
    style = ttk.Style()
    style.theme_use('clam')
    style.configure('.', background=BG, foreground=TEXT, borderwidth=0)
    style.configure('TNotebook', background=BG, borderwidth=0)
    style.configure('TNotebook.Tab', background=SURFACE, foreground=TEXT_DIM,
                    padding=[18, 8], font=('SegoeUI', 10))
    style.map('TNotebook.Tab', background=[('selected', SURFACE2)],
              foreground=[('selected', ACCENT)])
    style.configure('TFrame', background=BG)
    style.configure('Treeview', background=BG, foreground=TEXT, fieldbackground=BG,
                    borderwidth=0, font=('SegoeUI', 10), rowheight=28)
    style.configure('Treeview.Heading', background=SURFACE, foreground=TEXT,
                    font=('SegoeUI', 10, 'bold'), relief='flat', borderwidth=1)
    style.map('Treeview', background=[('selected', SURFACE2)],
              foreground=[('selected', ACCENT)])
    style.configure('TCombobox', fieldbackground=SURFACE, background=SURFACE2,
                    foreground=TEXT, selectbackground=ACCENT, selectforeground='#fff')
    style.configure('TSeparator', background=BORDER)
    style.configure('TScrollbar', background=SURFACE2, troughcolor=BG,
                    borderwidth=0, arrowsize=14)
    style.map('TScrollbar', background=[('active', BORDER)])


# ============================================================
# 业务逻辑（延迟导入避免循环）
# ============================================================
core = None

def _ensure_core():
    global core
    if core is None:
        gui_dir = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, gui_dir)
        import core as _core
        core = _core
    return core


# ============================================================
# 自定义组件
# ============================================================

def make_button(parent, text, command=None, bg='#3b4261', fg=TEXT, font_size=10,
                bold=False, cursor='hand2', padx=12, pady=5, **kw):
    font_weight = 'bold' if bold else 'normal'
    btn = tk.Button(parent, text=text, command=command,
                    bg=bg, fg=fg,
                    activebackground=kw.pop('active_bg', '#414868'),
                    activeforeground=kw.pop('active_fg', TEXT),
                    relief='flat', font=('SegoeUI', font_size, font_weight),
                    cursor=cursor, bd=0, padx=padx, pady=pady,
                    highlightthickness=0, **kw)
    return btn


def make_label(parent, text, bg=BG, fg=TEXT_DIM, font_size=10, bold=False, anchor='w', **kw):
    font_weight = 'bold' if bold else 'normal'
    lbl = tk.Label(parent, text=text, bg=bg, fg=fg,
                   font=('SegoeUI', font_size, font_weight), anchor=anchor, **kw)
    return lbl


# ============================================================
# 主应用
# ============================================================

class WebTextExtractorApp:
    def __init__(self):
        self.core = _ensure_core()
        self.root = tk.Tk()
        self.root.title('Web Text Extractor')
        self.root.geometry('1200x800')
        self.root.minsize(1000, 600)
        self.root.configure(bg=BG)

        apply_theme()

        # 数据
        self.templates = []
        self.folders = []
        self.current_nodes = []
        self.is_extracting = False

        # 构建 UI
        self._build_ui()
        self._bind_events()

        # 初始化
        self._load_templates()

    def _build_ui(self):
        # ===== 顶栏 =====
        header = tk.Frame(self.root, bg=SURFACE)
        header.pack(side='top', fill='x')
        make_label(header, '🔍 Web Text Extractor', bg=SURFACE, fg=ACCENT,
                  font_size=18, bold=True).pack(side='left', padx=20, pady=10)
        make_label(header, '可视化 XPath 文本提取工具（桌面版）', bg=SURFACE,
                  font_size=10).pack(side='left', padx=5, pady=10)

        # ===== Notebook =====
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(side='top', expand=True, fill='both', padx=10, pady=5)

        # Tab 1
        self.tab_templates = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_templates, text='  📋 模板管理  ')

        # Tab 2
        self.tab_selector = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_selector, text='  🎯 XPath 选择器  ')

        # Tab 3
        self.tab_extract = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_extract, text='  ⚡ 批量提取  ')

        self._build_tab_templates()
        self._build_tab_selector()
        self._build_tab_extract()

        # ===== 状态栏 =====
        statusbar = tk.Frame(self.root, bg=SURFACE)
        statusbar.pack(side='bottom', fill='x')
        self.statusbar = make_label(statusbar, '就绪', bg=SURFACE, fg=TEXT_DIM, font_size=9)
        self.statusbar.pack(side='left', fill='x', expand=True, padx=10, pady=3)

    # ---------- Tab 1: 模板管理 ----------
    def _build_tab_templates(self):
        tab = self.tab_templates

        # 工具栏
        toolbar = tk.Frame(tab, bg=SURFACE)
        toolbar.pack(side='top', fill='x')
        make_button(toolbar, '＋ 新建模板', self._on_new_template).pack(side='left', padx=10, pady=8)
        make_button(toolbar, '📁 新建文件夹', self._on_new_folder).pack(side='left', padx=5, pady=8)
        make_button(toolbar, '🔄 刷新', self._load_templates).pack(side='left', padx=5, pady=8)
        make_button(toolbar, '📂 打开输出目录', self._open_output_dir).pack(side='right', padx=10, pady=8)

        # 模板列表区域（用 Canvas + Scrollbar）
        list_frame = tk.Frame(tab, bg=BG)
        list_frame.pack(expand=True, fill='both', padx=10, pady=5)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side='right', fill='y')

        self.tpl_canvas = tk.Canvas(list_frame, bg=BG, highlightthickness=0,
                                    yscrollcommand=scrollbar.set)
        self.tpl_canvas.pack(side='left', expand=True, fill='both')
        scrollbar.configure(command=self.tpl_canvas.yview)

        self.tpl_inner = tk.Frame(self.tpl_canvas, bg=BG)
        self.tpl_canvas_window = self.tpl_canvas.create_window((0, 0), window=self.tpl_inner, anchor='nw')
        self.tpl_inner.bind('<Configure>',
                           lambda e: self.tpl_canvas.configure(scrollregion=self.tpl_canvas.bbox('all')))
        self.tpl_canvas.bind('<Configure>',
                            lambda e: self.tpl_canvas.itemconfig(self.tpl_canvas_window, width=e.width))

        # 鼠标滚轮
        self.tpl_canvas.bind_all('<MouseWheel>',
                                lambda e: self.tpl_canvas.yview_scroll(-1 * (e.delta // 120), 'units'))

    # ---------- Tab 2: XPath 选择器 ----------
    def _build_tab_selector(self):
        tab = self.tab_selector
        pane = tk.PanedWindow(tab, orient='horizontal', bg=BG, sashwidth=4, sashrelief='flat')
        pane.pack(expand=True, fill='both', padx=10, pady=10)

        # --- 左侧面板 ---
        left = tk.Frame(pane, bg=SURFACE, width=280)
        pane.add(left, minsize=250, width=280)

        make_label(left, '选择模板', bg=SURFACE).pack(anchor='w', padx=14, pady=(14, 2))
        self.sel_template_combo = ttk.Combobox(left, state='readonly')
        self.sel_template_combo.pack(fill='x', padx=14, pady=2)

        make_label(left, '输入网页 URL', bg=SURFACE).pack(anchor='w', padx=14, pady=(12, 2))
        self.sel_url_entry = tk.Entry(left, bg=SURFACE2, fg=TEXT, insertbackground=TEXT,
                                       font=('Consolas', 10), relief='flat', bd=5)
        self.sel_url_entry.pack(fill='x', padx=14, pady=2)

        self.btn_fetch = make_button(left, '🌐 抓取网页', self._on_fetch,
                                      bg='#3b4261', active_bg=ACCENT, active_fg='#fff',
                                      bold=True, font_size=11)
        self.btn_fetch.pack(fill='x', padx=14, pady=14)

        # 信息区
        info_frame = tk.Frame(left, bg=SURFACE)
        info_frame.pack(fill='x', padx=14, pady=5)
        self.sel_info_label = make_label(info_frame, '标题：-', bg=SURFACE, fg=TEXT,
                                          font_size=9, wraplength=240, justify='left')
        self.sel_info_label.pack(anchor='w')
        self.sel_node_count_label = make_label(info_frame, '节点数：-', bg=SURFACE, fg=ACCENT, font_size=9)
        self.sel_node_count_label.pack(anchor='w', pady=2)
        self.sel_render_label = make_label(info_frame, '', bg=SURFACE, fg=ORANGE, font_size=9, bold=True)
        self.sel_render_label.pack(anchor='w')

        # 已保存 XPath
        make_label(left, '已保存的 XPath 规则', bg=SURFACE, fg=ORANGE,
                  bold=True).pack(anchor='w', padx=14, pady=(18, 2))
        self.sel_saved_xpaths = tk.Text(left, bg=BG, fg=TEXT, font=('Consolas', 9),
                                         wrap='word', height=6, relief='flat', state='disabled',
                                         cursor='arrow', bd=5)
        self.sel_saved_xpaths.pack(fill='both', expand=True, padx=14, pady=2)

        # --- 右侧面板 ---
        right = tk.Frame(pane, bg=BG)
        pane.add(right)

        # 搜索
        search_frame = tk.Frame(right, bg=SURFACE)
        search_frame.pack(fill='x')
        self.node_search_entry = tk.Entry(search_frame, bg=SURFACE2, fg=TEXT, insertbackground=TEXT,
                                           font=('SegoeUI', 10), relief='flat', bd=8)
        self.node_search_entry.pack(fill='x', padx=10, pady=8)
        self.node_search_entry.insert(0, '🔍 搜索文本内容或 XPath...')
        self.node_search_entry.configure(fg=TEXT_DIM)

        # Treeview
        tree_frame = tk.Frame(right, bg=BG)
        tree_frame.pack(expand=True, fill='both', padx=10, pady=5)

        cols = ('tag', 'preview')
        self.node_tree = ttk.Treeview(tree_frame, columns=cols, selectmode='browse', show='tree headings')
        self.node_tree.heading('#0', text='☑')
        self.node_tree.heading('tag', text='标签')
        self.node_tree.heading('preview', text='文本预览')
        self.node_tree.column('#0', width=40, stretch=False, minwidth=40)
        self.node_tree.column('tag', width=60, stretch=False, minwidth=60)
        self.node_tree.column('preview', width=500, minwidth=200)

        tree_scroll = ttk.Scrollbar(tree_frame, orient='vertical', command=self.node_tree.yview)
        self.node_tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side='right', fill='y')
        self.node_tree.pack(side='left', expand=True, fill='both')

        # 底部
        footer = tk.Frame(right, bg=SURFACE)
        footer.pack(fill='x')
        self.selected_count_label = make_label(footer, '已选择 0 个节点', bg=SURFACE, fg=GREEN,
                                               bold=True)
        self.selected_count_label.pack(side='left', padx=15, pady=8)
        make_button(footer, '全选 / 取消', self._on_select_all).pack(side='right', padx=5, pady=8)
        make_button(footer, '💾 保存到模板', self._on_save_xpaths,
                   bg='#2d5a27', active_bg=GREEN, active_fg=BG,
                   bold=True).pack(side='right', padx=15, pady=8)

    # ---------- Tab 3: 批量提取 ----------
    def _build_tab_extract(self):
        tab = self.tab_extract
        pane = tk.PanedWindow(tab, orient='horizontal', bg=BG, sashwidth=4, sashrelief='flat')
        pane.pack(expand=True, fill='both', padx=10, pady=10)

        # --- 左侧 ---
        left = tk.Frame(pane, bg=SURFACE, width=320)
        pane.add(left, minsize=280, width=320)

        make_label(left, '选择模板', bg=SURFACE).pack(anchor='w', padx=14, pady=(14, 2))
        self.ext_template_combo = ttk.Combobox(left, state='readonly')
        self.ext_template_combo.pack(fill='x', padx=14, pady=2)

        # XPath 预览
        self.ext_xpath_preview = tk.Text(left, bg=BG, fg=TEXT, font=('Consolas', 9),
                                          wrap='word', height=4, relief='flat', state='disabled',
                                          cursor='arrow', bd=5)
        self.ext_xpath_preview.pack(fill='x', padx=14, pady=8)

        make_label(left, '输入 URL（每行一个，支持批量）', bg=SURFACE).pack(anchor='w', padx=14, pady=(8, 2))
        self.ext_urls_text = tk.Text(left, bg=BG, fg=TEXT, font=('Consolas', 10),
                                      wrap='word', height=10, insertbackground=TEXT, bd=5)
        self.ext_urls_text.pack(fill='both', expand=True, padx=14, pady=2)

        # 文件导入按钮
        btn_row = tk.Frame(left, bg=SURFACE)
        btn_row.pack(fill='x', padx=14, pady=6)
        make_button(btn_row, '📄 从文件导入', self._on_import_urls, font_size=9).pack(side='left')

        self.btn_extract = make_button(left, '⚡ 开始提取', self._on_extract,
                                        bg='#3b4261', active_bg=ACCENT, active_fg='#fff',
                                        bold=True, font_size=11)
        self.btn_extract.pack(fill='x', padx=14, pady=6)

        self.btn_download = make_button(left, '📂 打开输出目录', self._open_output_dir,
                                         bg='#2d5a27', active_bg=GREEN, active_fg=BG,
                                         bold=True)
        self.btn_download.pack(fill='x', padx=14, pady=4)

        # --- 右侧 ---
        right = tk.Frame(pane, bg=BG)
        pane.add(right)

        self.ext_result_stats = make_label(right, '等待提取...', font_size=10)
        self.ext_result_stats.pack(anchor='w', padx=10, pady=8)

        result_frame = tk.Frame(right, bg=BG)
        result_frame.pack(expand=True, fill='both', padx=10, pady=5)

        result_scroll = ttk.Scrollbar(result_frame)
        result_scroll.pack(side='right', fill='y')

        self.ext_result_text = tk.Text(result_frame, bg=BG, fg=TEXT, font=('SegoeUI', 10),
                                        wrap='word', relief='flat', state='disabled',
                                        cursor='arrow', bd=5,
                                        yscrollcommand=result_scroll.set)
        self.ext_result_text.pack(fill='both', expand=True)
        result_scroll.configure(command=self.ext_result_text.yview)

    # ============================================================
    # 事件绑定
    # ============================================================
    def _bind_events(self):
        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_changed)
        self.sel_template_combo.bind('<<ComboboxSelected>>', self._on_sel_template_changed)
        self.ext_template_combo.bind('<<ComboboxSelected>>', self._on_ext_template_changed)
        self.node_tree.bind('<Button-1>', self._on_node_tree_click)
        self.node_search_entry.bind('<FocusIn>', self._on_search_focus_in)
        self.node_search_entry.bind('<FocusOut>', self._on_search_focus_out)
        self.node_search_entry.bind('<KeyRelease>', self._on_node_search)
        self.sel_url_entry.bind('<Return>', lambda e: self._on_fetch())

    def _on_search_focus_in(self, event):
        if self.node_search_entry.get() == '🔍 搜索文本内容或 XPath...':
            self.node_search_entry.delete(0, 'end')
            self.node_search_entry.configure(fg=TEXT)

    def _on_search_focus_out(self, event):
        if not self.node_search_entry.get().strip():
            self.node_search_entry.insert(0, '🔍 搜索文本内容或 XPath...')
            self.node_search_entry.configure(fg=TEXT_DIM)

    def _set_status(self, msg):
        self.statusbar.configure(text=msg)
        self.root.update_idletasks()

    def _on_tab_changed(self, event):
        idx = self.notebook.index(self.notebook.select())
        if idx in (1, 2):
            self._refresh_template_combos()

    # ============================================================
    # Tab 1: 模板管理
    # ============================================================
    def _load_templates(self):
        templates = self.core.load_templates_list()
        folders = self.core.load_folders()
        for f in folders:
            f['count'] = sum(1 for t in templates if t.get('folder') == f['name'])
        self.templates = templates
        self.folders = folders
        self._render_template_list()
        self._refresh_template_combos()

    def _refresh_template_combos(self):
        names = [''] + [t['name'] for t in self.templates]
        self.sel_template_combo['values'] = names
        self.ext_template_combo['values'] = names

    def _render_template_list(self):
        for w in self.tpl_inner.winfo_children():
            w.destroy()

        if not self.templates and not self.folders:
            make_label(self.tpl_inner, '还没有模板，点击「新建模板」开始',
                      fg=TEXT_DIM, font_size=12).pack(pady=60)
            return

        # 文件夹
        for folder in self.folders:
            self._render_folder(self.tpl_inner, folder)

        # 未分类
        unclassified = [t for t in self.templates if not t.get('folder')]
        if unclassified:
            make_label(self.tpl_inner, '📋 未分类模板', font_size=10).pack(fill='x', padx=16, pady=(18, 5))
            row = tk.Frame(self.tpl_inner, bg=BG)
            row.pack(fill='x', padx=16, pady=2)
            for t in unclassified:
                self._render_template_card(row, t)

    def _render_folder(self, parent, folder):
        frame = tk.Frame(parent, bg=SURFACE)
        frame.pack(fill='x', padx=16, pady=4)

        top = tk.Frame(frame, bg=SURFACE)
        top.pack(fill='x', padx=12, pady=8)
        make_label(top, f'📁 {folder["name"]}', bg=SURFACE, fg=ORANGE,
                  bold=True).pack(side='left')
        make_label(top, f'{folder.get("count", 0)} 个模板', bg=SURFACE,
                  font_size=9).pack(side='left', padx=15)
        make_button(top, '✏️', lambda n=folder['name']: self._rename_folder(n),
                   font_size=10, padx=4, pady=2).pack(side='right', padx=2)
        make_button(top, '🗑️', lambda n=folder['name']: self._delete_folder(n),
                   font_size=10, padx=4, pady=2).pack(side='right', padx=2)

        folder_tpls = [t for t in self.templates if t.get('folder') == folder['name']]
        if folder_tpls:
            sub = tk.Frame(frame, bg=SURFACE2)
            sub.pack(fill='x', padx=30, pady=(0, 6))
            for t in folder_tpls:
                self._render_template_card(sub, t)

    def _render_template_card(self, parent, template):
        frame = tk.Frame(parent, bg=SURFACE2, padx=12, pady=8, cursor='hand2')
        frame.pack(side='left', padx=4, pady=2)

        make_label(frame, template['name'], bg=SURFACE2, fg=TEXT,
                  bold=True).pack(anchor='w')
        make_label(frame, f'{template.get("xpath_count", 0)} 条规则 | {template.get("updated", "")[:10]}',
                  bg=SURFACE2, font_size=8).pack(anchor='w')

        for w in frame.winfo_children():
            w.bind('<Button-1>', lambda e, n=template['name']: self._use_template_in_selector(n))

        make_button(frame, '🗑️', lambda n=template['name']: self._delete_template(n),
                   font_size=8, padx=2, bg=SURFACE2).place(relx=1.0, rely=0.0, anchor='ne')

    def _on_new_template(self):
        name = simpledialog.askstring('新建模板', '请输入模板名称：', parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        if len(name) > 30:
            messagebox.showwarning('提示', '模板名称不能超过30个字符')
            return
        if re.match(r'^https?://', name, re.I):
            messagebox.showwarning('提示', '请输入模板名称，不要输入 URL')
            return
        ok, data = self.core.create_template(name)
        if not ok:
            messagebox.showerror('错误', data)
            return
        messagebox.showinfo('成功', f'模板「{name}」创建成功！')
        self._load_templates()

    def _on_new_folder(self):
        name = simpledialog.askstring('新建文件夹', '请输入文件夹名称：', parent=self.root)
        if not name or not name.strip():
            return
        ok, data = self.core.create_folder(name.strip())
        if not ok:
            messagebox.showerror('错误', data)
            return
        self._load_templates()

    def _rename_folder(self, old_name):
        new_name = simpledialog.askstring('重命名文件夹', f'将「{old_name}」重命名为：', parent=self.root)
        if not new_name or not new_name.strip():
            return
        ok, data = self.core.rename_folder(old_name, new_name.strip())
        if not ok:
            messagebox.showerror('错误', data)
            return
        self._load_templates()

    def _delete_folder(self, name):
        if not messagebox.askyesno('确认', f'确定删除文件夹「{name}」？\n里面的模板会变为未分类。'):
            return
        ok, msg = self.core.delete_folder(name)
        if not ok:
            messagebox.showerror('错误', msg)
            return
        self._load_templates()

    def _delete_template(self, name):
        if not messagebox.askyesno('确认', f'确定删除模板「{name}」？'):
            return
        ok, msg = self.core.delete_template(name)
        if not ok:
            messagebox.showerror('错误', msg)
            return
        self._load_templates()

    def _use_template_in_selector(self, name):
        self.notebook.select(1)
        self.sel_template_combo.set(name)
        self._on_sel_template_changed(None)

    def _open_output_dir(self):
        os.startfile(self.core.OUTPUT_DIR)

    # ============================================================
    # Tab 2: XPath 选择器
    # ============================================================
    def _on_sel_template_changed(self, event):
        name = self.sel_template_combo.get()
        if not name:
            self.sel_saved_xpaths.configure(state='normal')
            self.sel_saved_xpaths.delete('1.0', 'end')
            self.sel_saved_xpaths.configure(state='disabled')
            return
        data = self.core.load_template_detail(name)
        if not data:
            return
        xpaths = data.get('xpaths', [])
        self.sel_saved_xpaths.configure(state='normal')
        self.sel_saved_xpaths.delete('1.0', 'end')
        self.sel_saved_xpaths.insert('1.0', '\n'.join(f'{i+1}. {xp}' for i, xp in enumerate(xpaths)) if xpaths else '(暂无规则)')
        self.sel_saved_xpaths.configure(state='disabled')
        if data.get('source_url'):
            self.sel_url_entry.delete(0, 'end')
            self.sel_url_entry.insert(0, data['source_url'])

    def _on_fetch(self):
        template_name = self.sel_template_combo.get()
        url = self.sel_url_entry.get().strip()
        if not template_name:
            messagebox.showwarning('提示', '请先选择模板')
            return
        if not url:
            messagebox.showwarning('提示', '请输入 URL')
            return
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url

        self._set_status('正在抓取...')
        self.sel_info_label.configure(text='抓取中，请稍候...')
        self.btn_fetch.configure(state='disabled')
        self.root.update_idletasks()

        def do_fetch():
            try:
                html, final_url, error, render_mode = self.core.fetch_page(url)
                self.root.after(0, lambda: self._fetch_done(html, final_url, error, render_mode))
            except Exception as e:
                self.root.after(0, lambda: self._fetch_done(None, url, str(e), None))

        threading.Thread(target=do_fetch, daemon=True).start()

    def _fetch_done(self, html, final_url, error, render_mode):
        self.btn_fetch.configure(state='normal')
        if error:
            self._set_status(f'抓取失败')
            self.sel_info_label.configure(text=f'错误: {error}')
            messagebox.showerror('抓取失败', error)
            return

        tree = self.core.lxml_html.fromstring(html)
        self.current_nodes = self.core.extract_text_nodes(tree)

        title = tree.findtext('.//title', '').strip()
        self.sel_info_label.configure(text=f'标题：{title or "(无标题)"}')
        self.sel_node_count_label.configure(text=f'节点数：{len(self.current_nodes)}')
        self.sel_render_label.configure(
            text='⚡ JS渲染 (Edge)' if render_mode == 'js' else '🚀 直接请求',
            fg=ORANGE if render_mode == 'js' else GREEN
        )

        self._render_node_tree('')
        self._update_selected_count()
        self._set_status(f'提取到 {len(self.current_nodes)} 个文本节点')

    def _render_node_tree(self, keyword):
        self.node_tree.delete(*self.node_tree.get_children())
        if not self.current_nodes:
            return

        filtered = list(range(len(self.current_nodes)))
        if keyword:
            kw = keyword.lower()
            filtered = [i for i in filtered
                       if kw in self.current_nodes[i]['text'].lower()
                       or kw in self.current_nodes[i]['xpath'].lower()
                       or kw in self.current_nodes[i]['tag'].lower()]

        # 按 parent_xpath 分组
        groups = {}
        for i in filtered:
            pxp = self.current_nodes[i]['parent_xpath']
            groups.setdefault(pxp, []).append(i)

        for pxp, indices in groups.items():
            label = self.current_nodes[indices[0]].get('group_label', pxp)
            gid = self.node_tree.insert('', 'end', text='📂', values=(label, f'{len(indices)} 个节点'))
            for i in indices:
                node = self.current_nodes[i]
                preview = node['text'][:120] + ('...' if len(node['text']) > 120 else '')
                check = '☑' if node['selected'] else '☐'
                self.node_tree.insert(gid, 'end', iid=str(i), text=check,
                                     values=(f'<{node["tag"]}>', preview))

    def _on_node_search(self, event):
        text = self.node_search_entry.get().strip()
        if text == '🔍 搜索文本内容或 XPath...':
            text = ''
        self._render_node_tree(text)

    def _on_node_tree_click(self, event):
        item = self.node_tree.identify_row(event.y)
        if item and item.isdigit():
            idx = int(item)
            if 0 <= idx < len(self.current_nodes):
                node = self.current_nodes[idx]
                node['selected'] = not node['selected']
                self.node_tree.item(item, text='☑' if node['selected'] else '☐')
                self._update_selected_count()

    def _on_select_all(self):
        if not self.current_nodes:
            return
        new_state = not all(n['selected'] for n in self.current_nodes)
        for node in self.current_nodes:
            node['selected'] = new_state
        for i in range(len(self.current_nodes)):
            try:
                self.node_tree.item(str(i), text='☑' if self.current_nodes[i]['selected'] else '☐')
            except tk.TclError:
                pass
        self._update_selected_count()

    def _update_selected_count(self):
        count = sum(1 for n in self.current_nodes if n['selected'])
        self.selected_count_label.configure(text=f'已选择 {count} 个节点')

    def _on_save_xpaths(self):
        template_name = self.sel_template_combo.get()
        url = self.sel_url_entry.get().strip()
        if not template_name:
            messagebox.showwarning('提示', '请先选择模板')
            return
        selected = [n['xpath'] for n in self.current_nodes if n['selected']]
        if not selected:
            messagebox.showwarning('提示', '请至少选择一个节点')
            return
        unique = list(dict.fromkeys(selected))
        merged = self.core.merge_xpaths(unique)
        ok, data = self.core.update_template_xpaths(template_name, merged, url)
        if not ok:
            messagebox.showerror('错误', data)
            return
        msg = f'已保存 {len(merged)} 条 XPath 规则到模板「{template_name}」'
        if len(merged) < len(unique):
            msg += f'\n（自动合并 {len(unique)} → {len(merged)} 条）'
        messagebox.showinfo('成功', msg)
        self._load_templates()
        self._on_sel_template_changed(None)

    # ============================================================
    # Tab 3: 批量提取
    # ============================================================
    def _on_ext_template_changed(self, event):
        name = self.ext_template_combo.get()
        if not name:
            self.ext_xpath_preview.configure(state='normal')
            self.ext_xpath_preview.delete('1.0', 'end')
            self.ext_xpath_preview.configure(state='disabled')
            return
        data = self.core.load_template_detail(name)
        if not data:
            return
        xpaths = data.get('xpaths', [])
        self.ext_xpath_preview.configure(state='normal')
        self.ext_xpath_preview.delete('1.0', 'end')
        if xpaths:
            self.ext_xpath_preview.insert('1.0', '\n'.join(f'{i+1}. {xp}' for i, xp in enumerate(xpaths)))
        else:
            self.ext_xpath_preview.insert('1.0', '(暂无 XPath 规则)')
        self.ext_xpath_preview.configure(state='disabled')

    def _on_import_urls(self):
        filepath = filedialog.askopenfilename(
            parent=self.root, title='选择 URL 文件',
            filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')])
        if not filepath:
            return
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                text = f.read()
            urls = re.findall(r'https?://[^\s<>\'")\]）]+', text)
            urls = [re.sub(r'[,;。，；！？!?\.\s]+$', '', u) for u in urls]
            if not urls:
                messagebox.showinfo('提示', '未找到有效 URL')
                return
            existing = self.ext_urls_text.get('1.0', 'end').strip()
            existing_urls = set(existing.split('\n')) if existing else set()
            new_urls = [u for u in urls if u not in existing_urls]
            if not new_urls:
                messagebox.showinfo('提示', '所有 URL 已存在')
                return
            content = (existing + '\n' if existing else '') + '\n'.join(new_urls)
            self.ext_urls_text.delete('1.0', 'end')
            self.ext_urls_text.insert('1.0', content)
            messagebox.showinfo('成功', f'已导入 {len(new_urls)} 个 URL')
        except Exception as e:
            messagebox.showerror('错误', f'读取文件失败: {e}')

    def _on_extract(self):
        if self.is_extracting:
            return
        template_name = self.ext_template_combo.get()
        urls_text = self.ext_urls_text.get('1.0', 'end').strip()
        if not template_name:
            messagebox.showwarning('提示', '请选择模板')
            return
        if not urls_text:
            messagebox.showwarning('提示', '请输入 URL')
            return
        urls = [u.strip() for u in urls_text.split('\n') if u.strip()]
        urls = [u if u.startswith(('http://', 'https://')) else f'https://{u}' for u in urls]

        self.is_extracting = True
        self.btn_extract.configure(state='disabled', text='⏳ 提取中...')
        self.ext_result_text.configure(state='normal')
        self.ext_result_text.delete('1.0', 'end')
        self.ext_result_stats.configure(text='正在提取中...', fg=TEXT_DIM)
        self._set_status('批量提取中...')

        def progress(msg):
            self.root.after(0, lambda: self._append_result(msg + '\n'))

        def do_extract():
            try:
                result, error = self.core.batch_extract(template_name, urls, progress)
                self.root.after(0, lambda: self._extract_done(result, error))
            except Exception as e:
                self.root.after(0, lambda: self._extract_done(None, str(e)))

        threading.Thread(target=do_extract, daemon=True).start()

    def _append_result(self, text):
        self.ext_result_text.configure(state='normal')
        self.ext_result_text.insert('end', text)
        self.ext_result_text.see('end')
        self.ext_result_text.configure(state='disabled')

    def _extract_done(self, result, error):
        self.is_extracting = False
        self.btn_extract.configure(state='normal', text='⚡ 开始提取')
        if error:
            self.ext_result_stats.configure(text=f'失败: {error}', fg=RED)
            self._set_status('提取失败')
            messagebox.showerror('提取失败', error)
            return

        stats = (f'模板: {result["template_name"]} | '
                f'成功: {result["success_count"]}/{result["total_urls"]} | '
                f'文本: {result["total_texts"]} 条')
        if result['error_count'] > 0:
            stats += f' | 失败: {result["error_count"]}'
        self.ext_result_stats.configure(text=stats, fg=GREEN)

        self.ext_result_text.configure(state='normal')
        self.ext_result_text.delete('1.0', 'end')
        for r in result['results']:
            self.ext_result_text.insert('end', f'\n{"=" * 60}\n📄 {r["url"]}\n({r["text_count"]} 条)\n\n')
            for t in r['texts']:
                self.ext_result_text.insert('end', f'  {t["text"][:200]}\n\n')
        if result['errors']:
            self.ext_result_text.insert('end', '\n❌ 错误:\n')
            for e in result['errors']:
                self.ext_result_text.insert('end', f'  {e["url"]}: {e["error"]}\n')
        self.ext_result_text.configure(state='disabled')

        self._set_status(f'提取完成 - {result["total_texts"]} 条文本')
        if messagebox.askyesno('提取完成',
                              f'成功: {result["success_count"]}/{result["total_urls"]}\n'
                              f'文本: {result["total_texts"]} 条\n\n打开输出目录？'):
            os.startfile(self.core.OUTPUT_DIR)

    # ============================================================
    # 主循环
    # ============================================================
    def run(self):
        self.root.mainloop()


if __name__ == '__main__':
    app = WebTextExtractorApp()
    app.run()
