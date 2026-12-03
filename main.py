"""US factory English GUI for GRG-4361 FQC read-only verification."""
import datetime as dt
import json
import logging
import queue
import re
import threading
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
from grg4361 import Inspector
from openpyxl import Workbook
from master_record import sync_master, MASTER_NAME
from range_check import CONFIG_NAME, load_range, validate_config, check_duplicate
from credential_store import get_password, set_password
from tkinter import simpledialog
from production_data import import_and_activate, active_production, range_values, to_txt
from gui_diagnostics import GuiDiagnostics

APP='GRG-4361 FQC Test Tool V1.0.13'

def application_directory():
    """Return EXE folder in frozen mode, project folder for source execution."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

ROOT=application_directory()/'Records'


def make_logger(directory):
    directory.mkdir(parents=True,exist_ok=True)
    logger=logging.getLogger('fqc'); logger.handlers.clear();logger.setLevel(logging.DEBUG)
    for filename,level in [('execution.log',logging.INFO),('debug.log',logging.DEBUG)]:
        h=logging.FileHandler(directory/filename,encoding='utf-8');h.setLevel(level)
        h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'));logger.addHandler(h)
    return logger

def save_record(directory,overall,rows,details,sn="",operator="",scans=None):
    now=dt.datetime.now().astimezone().isoformat(timespec='seconds')
    payload={'timestamp':now,'overall':overall,'results':rows,'details':details,'dut_sn':sn,'operator':operator,'label_scans':scans or {},'production_data':details.get('production_data')}
    (directory/'result.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False),encoding='utf-8')
    with (directory/'test.log').open('w',encoding='utf-8') as f:
        f.write(f'{now} Overall: {overall}\n')
        for row in rows: f.write(f"{row['item']} | {row['expected']} | {row['actual']} | {row['result']}\n")
    wb=Workbook(); ws=wb.active; ws.title='FQC Result'
    ws.append(['GRG-4361 FQC Test Tool V1.0.13',now,overall]);ws.append(['Test Item','Expected','Actual','Result'])
    for row in rows:ws.append([row[k] for k in ('item','expected','actual','result')])
    ws.freeze_panes='A3';ws.auto_filter.ref=f'A2:D{ws.max_row}'
    for col,width in {'A':31,'B':44,'C':41,'D':17}.items():ws.column_dimensions[col].width=width
    production=details.get('production_data')
    if production:
        pws=wb.create_sheet('Production Info')
        pws.append(['Section','Parameter','Value'])
        for sec,items in production['settings'].items():
            for key,val in items.items():pws.append([sec,key,val])
        for key in ('source','source_file','sha256','import_time','activated_by'):
            pws.append(['TRACEABILITY',key,production.get(key,'')])
        for col,width in [('A',23),('B',28),('C',67)]:pws.column_dimensions[col].width=width
    wb.save(directory/'FQC_Result.xlsx')

class App:
    def __init__(self,root):
        self.root=root;root.title(APP);root.geometry('1240x810');root.minsize(840,540)
        self.gui_log = GuiDiagnostics(ROOT / 'GUI_Diagnostics')
        self.gui_log.start()
        self.range_dialog = None
        self.root.report_callback_exception = self._gui_exception
        self.root.protocol('WM_DELETE_WINDOW', self._close_application)
        self.q=queue.Queue();self.host=tk.StringVar(value='192.168.1.1');self.user=tk.StringVar(value='root')
        self.sn=tk.StringVar();self.label_mac=tk.StringVar();self.label_gpon=tk.StringVar();self.fw=tk.StringVar();self.operator=tk.StringVar();self.status=tk.StringVar(value='READY FOR SCAN')
        top=ttk.Frame(root,padding=12);top.pack(fill='x')
        for label,var,width in [('Router IP',self.host,18),('Approved FW',self.fw,18),('Operator',self.operator,13)]:
            cell=ttk.Frame(top);cell.pack(side='left',padx=4)
            ttk.Label(cell,text=label).pack(anchor='w')
            ttk.Entry(cell,textvariable=var,width=width,show='*' if label=='Password' else '').pack()
        bar=ttk.Frame(root,padding=(14,9));bar.pack(fill='x')
        self.btn=ttk.Button(bar,text='START READ-ONLY CHECK',command=self.start)
        self.btn.pack(side='right',padx=8)
        self.status_banner=tk.Label(bar,textvariable=self.status,font=('Arial',17,'bold'),bg='#DDEBFF',fg='#153C82',anchor='w',padx=12,pady=5)
        self.status_banner.pack(side='left',padx=10,fill='x',expand=True)
        scan_frame=ttk.LabelFrame(root,text='Chassis Label Barcode Scan',padding=10)
        scan_frame.pack(fill='x',padx=14,pady=6)
        self.scan_entries=[]
        for index,(label,var) in enumerate([('Scan SN (20 characters)',self.sn),('Scan MAC (12 hex)',self.label_mac),('Scan GPON SN (12 characters)',self.label_gpon)]):
            ttk.Label(scan_frame,text=label,width=29).grid(row=index,column=0,sticky='w',pady=4)
            entry=ttk.Entry(scan_frame,textvariable=var,width=44,font=('Arial',12))
            entry.grid(row=index,column=1,sticky='ew',pady=4)
            self.scan_entries.append(entry)
        scan_frame.columnconfigure(1,weight=1)
        for idx,entry in enumerate(self.scan_entries[:-1]):
            entry.bind('<Return>',lambda event,i=idx:self.scan_entries[i+1].focus_set())
        self.scan_entries[-1].bind('<Return>',lambda event:self.btn.focus_set())
        self.scan_entries[0].focus_set()
        self.last_run_dir=None
        self.production_info=None
        try:self.production_info=active_production(ROOT)
        except Exception as exc:messagebox.showerror('Production Data Error',str(exc))
        self.record_note=tk.StringVar(value='Record: Not started')
        root.option_add('*Font','Arial 10')
        menu=tk.Menu(root);tools=tk.Menu(menu,tearoff=False)
        tools.add_command(label='Open Records',command=self.open_records)
        tools.add_command(label='Open Last Run Logs',command=self.open_last_logs)
        tools.add_command(label='Open Master',command=self.open_master)
        tools.add_command(label='Sync Master',command=self.sync_master_manual)
        tools.add_command(label='Production Range Settings',command=self.range_settings)
        tools.add_command(label='Import Production Data TXT',command=self.import_production)
        tools.add_command(label='View Active Production Data',command=self.view_production)
        tools.add_command(label='Switch to Manual Settings',command=self.activate_manual)
        tools.add_command(label='Export Active Production TXT',command=self.export_production)
        tools.add_command(label='Set Router Credential',command=self.set_router_credential)
        menu.add_cascade(label='Maintenance',menu=tools);root.configure(menu=menu)
        columns=('item','expected','actual','result')
        area=ttk.Frame(root,padding=12);area.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(area,columns=columns,show='headings')
        for k,heading,width in zip(columns,['Test Item','Expected / Rule','Actual Value','Result'],[230,270,290,110]):
            self.tree.heading(k,text=heading);self.tree.column(k,width=width,stretch=True)
        sb=ttk.Scrollbar(area,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=sb.set)
        self.tree.tag_configure('PASS',background='#E2F5E7',foreground='#116227')
        self.tree.tag_configure('FAIL',background='#FFE0E0',foreground='#990000')
        self.tree.tag_configure('ERROR',background='#FFD9D9',foreground='#860000')
        self.tree.tag_configure('REVIEW',background='#FFF0CE',foreground='#8A5900')
        self.tree.tag_configure('INFO',foreground='#666666')
        self.tree.pack(side='left',fill='both',expand=True);sb.pack(side='left',fill='y')
        self.failure_frame=ttk.LabelFrame(root,text='FAILURE / ERROR SUMMARY',padding=5)
        self.failure_frame.pack(fill='x',padx=12,pady=4)
        self.failure_text=tk.Text(self.failure_frame,height=3,wrap='word',state='disabled',font=('Arial',11),bg='#FFF2F2')
        self.failure_text.pack(fill='x')
        self.lot_banner=tk.StringVar(value='PRODUCTION DATA: Manual Settings')
        ttk.Label(root,textvariable=self.lot_banner,padding=(12,2)).pack(anchor='w')
        ttk.Label(root,textvariable=self.record_note,padding=(12,2)).pack(anchor='w')
        self.refresh_production_label()
        ttk.Label(root,text='Read-only: no reset, write, or OLT operations',padding=(12,4)).pack(anchor='w')
        root.after(100,self.poll)
        root.after(1000,self._gui_heartbeat)

    def _gui_exception(self, exc_type, exc_value, traceback_obj):
        self.gui_log.logger.error('GUI_CALLBACK_EXCEPTION', exc_info=(exc_type,exc_value,traceback_obj))
        try:messagebox.showerror('GUI Error', 'Unexpected GUI error. See Records\\GUI_Diagnostics.')
        except Exception:self.gui_log.logger.exception('GUI_ERROR_DIALOG_FAILED')

    def _gui_heartbeat(self):
        self.gui_log.pulse()
        self.root.after(1000,self._gui_heartbeat)

    def _close_application(self):
        self.gui_log.log('MAIN_WINDOW_CLOSE')
        self.gui_log.shutdown()
        self.root.destroy()

    def open_folder(self, path):
        path=Path(path)
        if not path.exists():
            messagebox.showinfo('Records', 'Folder not found: '+str(path));return
        try:
            if sys.platform=='win32': os.startfile(str(path))
            elif sys.platform=='darwin': subprocess.Popen(['open',str(path)])
            else: subprocess.Popen(['xdg-open',str(path)])
        except Exception as exc: messagebox.showerror('Open Records Error',str(exc))
    def open_records(self): self.open_folder(ROOT)
    def open_last_logs(self):
        if self.last_run_dir: self.open_folder(self.last_run_dir)
        else: messagebox.showinfo('Records','Run a test first.')
    def open_master(self):
        master=ROOT/MASTER_NAME
        if master.exists():
            try:
                if sys.platform=='win32':os.startfile(str(master))
                else:self.open_folder(ROOT)
            except Exception as exc:messagebox.showerror('Open Master Error',str(exc))
        else:messagebox.showinfo('Master Record','No Master Record yet. Run a test or SYNC MASTER.')
    def sync_master_manual(self):
        def job():
            try:self.q.put(('sync',str(sync_master(ROOT)),[],str(ROOT)))
            except Exception as exc:self.q.put(('sync_error',str(exc),[],str(ROOT)))
        threading.Thread(target=job,daemon=True).start()
    def set_router_credential(self):
        password=simpledialog.askstring('Router Credential','Enter router password for root (stored in Windows Credential Manager):',show='*',parent=self.root)
        if password is None:return
        try:
            set_password(password)
            messagebox.showinfo('Credential','Router credential stored for this Windows user.')
        except Exception as exc:messagebox.showerror('Credential Error',str(exc))

    def range_settings(self):
        """Non-modal, independently task-switchable settings window.

        Do not use transient/grab_set here: in Windows 11 the owner window can
        reappear without the grabbed child, leaving an apparently locked UI.
        """
        if self.range_dialog is not None:
            try:
                if self.range_dialog.winfo_exists():
                    self.gui_log.log('RANGE_WINDOW_REOPEN',geometry=self.range_dialog.geometry())
                    self.range_dialog.deiconify()
                    self.range_dialog.lift()
                    self.range_dialog.focus_set()
                    return
            except tk.TclError:
                self.range_dialog = None
        try:current=load_range(ROOT/CONFIG_NAME)
        except Exception as exc:messagebox.showerror('Range Error',str(exc),parent=self.root);return
        dialog=tk.Toplevel(self.root)
        self.range_dialog=dialog
        dialog.title('Production Range Settings')
        dialog.resizable(False,False)
        # A standalone Toplevel intentionally has no transient parent / grab.
        # It remains independently available to the Windows task switcher.
        dialog.geometry(f'+{max(0,self.root.winfo_rootx()+75)}+{max(0,self.root.winfo_rooty()+65)}')
        self.gui_log.log('RANGE_WINDOW_OPEN',geometry=dialog.geometry(),modal=False)
        def event_log(event_name):
            def capture(event):
                if event.widget is dialog:
                    try:self.gui_log.log(event_name,geometry=dialog.geometry(),state=dialog.state())
                    except tk.TclError:pass
            return capture
        for event_name,tk_event in [('RANGE_FOCUS_IN','<FocusIn>'),('RANGE_FOCUS_OUT','<FocusOut>'),
                                    ('RANGE_MAP','<Map>'),('RANGE_UNMAP','<Unmap>')]:
            dialog.bind(tk_event,event_log(event_name),add='+')
        values={};fields=[('sn_start','SN Start'),('sn_end','SN End'),('mac_start','MAC Start'),('mac_end','MAC End'),('mac_quantity','MACs per DUT')]
        first_entry=None
        for i,(key,label) in enumerate(fields):
            ttk.Label(dialog,text=label).grid(row=i,column=0,padx=12,pady=7,sticky='w')
            var=tk.StringVar(value=str((current or {}).get(key,'4' if key=='mac_quantity' else '')))
            entry=ttk.Entry(dialog,textvariable=var,width=37)
            entry.grid(row=i,column=1,padx=12,pady=7)
            if first_entry is None:first_entry=entry
            values[key]=var
        def close(reason):
            self.gui_log.log('RANGE_WINDOW_CLOSE',reason=reason)
            if self.range_dialog is dialog:self.range_dialog=None
            dialog.destroy()
        def save():
            data={k:v.get().strip() for k,v in values.items()}
            try:
                validate_config(data);ROOT.mkdir(parents=True,exist_ok=True)
                (ROOT/CONFIG_NAME).write_text(json.dumps(data,indent=2),encoding='utf-8')
            except Exception as exc:
                self.gui_log.log('RANGE_SAVE_ERROR',error=type(exc).__name__)
                messagebox.showerror('Range Error',str(exc),parent=dialog)
                return
            self.gui_log.log('RANGE_SAVE_SUCCESS')
            close('save')
            messagebox.showinfo('Range','Approved ranges saved. Verify allocation step with factory before release.',parent=self.root)
        buttons=ttk.Frame(dialog)
        buttons.grid(row=len(fields),column=0,columnspan=2,pady=12)
        ttk.Button(buttons,text='Save Settings',command=save).pack(side='left',padx=7)
        ttk.Button(buttons,text='Cancel',command=lambda:close('cancel')).pack(side='left',padx=7)
        dialog.protocol('WM_DELETE_WINDOW',lambda:close('window_x'))
        dialog.bind('<Escape>',lambda _event:close('escape'))
        if first_entry is not None:dialog.after_idle(first_entry.focus_set)

    def refresh_production_label(self):
        if self.production_info:
            d=self.production_info['settings'];g=d['GENERAL']
            self.lot_banner.set(f"ACTIVE LOT: {g['PRODUCTION_MO']} | BOM: {g['BOM_PN']} | PO: {g['CUSTOMER_PO']} | TXT")
            self.host.set(d['DEVICE']['ROUTER_IP']);self.fw.set(d['DEVICE']['APPROVED_FW'])
        else:self.lot_banner.set('PRODUCTION DATA: Manual Range Settings (no TXT lot active)')
    def import_production(self):
        if str(self.btn['state'])=='disabled':messagebox.showwarning('Testing','Cannot switch lots during testing');return
        filename=filedialog.askopenfilename(title='Import Production Data',filetypes=[('Production TXT','*.txt')])
        if not filename:return
        try:
            raw=Path(filename).read_text(encoding='utf-8-sig')
            from production_data import parse_production_text
            values=parse_production_text(raw)
            g=values['GENERAL']
            if not messagebox.askyesno('Activate Production Lot',f"MO: {g['PRODUCTION_MO']}\nBOM: {g['BOM_PN']}\nPO: {g['CUSTOMER_PO']}\nQty: {g['PRODUCTION_QTY']}\n\nActivate this lot?"):return
            info=import_and_activate(raw,ROOT,filename,self.operator.get().strip())
            self.production_info=info;self.refresh_production_label()
            messagebox.showinfo('Production Data','Production lot validated and activated. Original TXT snapshot preserved.')
        except Exception as exc:messagebox.showerror('Production Data Import Error',str(exc))
    def activate_manual(self):
        if str(self.btn['state'])=='disabled':messagebox.showwarning('Testing','Cannot change mode during testing');return
        if not messagebox.askyesno('Manual Mode','Deactivate imported TXT lot and use manual range settings?'):return
        current=ROOT/'active_production.json'
        if current.is_file():
            archive=ROOT/'Production_Snapshots'/('deactivated_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'.json')
            archive.parent.mkdir(parents=True,exist_ok=True)
            current.replace(archive)
        self.production_info=None;self.refresh_production_label()
        messagebox.showinfo('Manual Mode','Manual range settings now active. Review Router IP and Approved FW.')
    def view_production(self):
        if not self.production_info:messagebox.showinfo('Production Data','No TXT lot active. Manual range settings are in use.');return
        info=self.production_info
        messagebox.showinfo('Active Production Data',to_txt(info['settings'])[:3900]+'\nSHA256: '+info['sha256'])
    def export_production(self):
        if not self.production_info:messagebox.showwarning('Production Data','No active TXT lot');return
        filename=filedialog.asksaveasfilename(defaultextension='.txt',filetypes=[('TXT','*.txt')])
        if filename:Path(filename).write_text(to_txt(self.production_info['settings']),encoding='utf-8')

    def led_confirm(self,title,instructions):
        """Blocking operator decision; focus PASS but never default to PASS silently."""
        dialog=tk.Toplevel(self.root);dialog.title(title);dialog.transient(self.root)
        dialog.resizable(False,False)
        self.gui_log.log('LED_DIALOG_OPEN',title=title)
        dialog.grab_set()
        self.gui_log.log('LED_DIALOG_GRAB_ACQUIRED',title=title)
        result={'value':None}
        ttk.Label(dialog,text=title,font=('Arial',15,'bold'),padding=15).pack()
        ttk.Label(dialog,text=instructions,justify='left',padding=12,font=('Arial',11)).pack()
        phone_choice=None
        if 'FUNCTIONAL LED CHECK' in title:
            ttk.Label(dialog,text='Phone LED / FXS (off-hook):',font=('Arial',11,'bold')).pack(anchor='w',padx=15)
            phone_choice=tk.StringVar(value='PASS')
            options=ttk.Frame(dialog);options.pack(anchor='w',padx=15)
            ttk.Radiobutton(options,text='PASS - Green blinking',variable=phone_choice,value='PASS').pack(side='left',padx=5)
            ttk.Radiobutton(options,text='FAIL',variable=phone_choice,value='FAIL').pack(side='left',padx=5)
        buttons=ttk.Frame(dialog,padding=12);buttons.pack()
        def choose(value):
            if phone_choice is not None:self.phone_led_result=phone_choice.get() if value=='PASS' else ('FAIL' if value=='FAIL' and phone_choice.get()=='FAIL' else 'NOT TESTED')
            result['value']=value
            self.gui_log.log('LED_DIALOG_CLOSE',title=title,decision=value)
            try:dialog.grab_release()
            except tk.TclError:pass
            dialog.destroy()
        good=ttk.Button(buttons,text='PASS',command=lambda:choose('PASS'),width=17)
        good.pack(side='left',padx=12)
        ttk.Button(buttons,text='FAIL',command=lambda:choose('FAIL'),width=17).pack(side='left',padx=12)
        good.focus_set();dialog.bind('<Return>',lambda _event:choose('PASS'))
        dialog.protocol('WM_DELETE_WINDOW',lambda:choose('CANCEL'))
        try:self.root.wait_window(dialog)
        finally:
            self.gui_log.log('LED_DIALOG_WAIT_FINISHED',title=title)
        return result['value']
    def start(self):
        if self.range_dialog is not None and self.range_dialog.winfo_exists():
            self.gui_log.log('START_BLOCKED_RANGE_DIALOG_OPEN')
            messagebox.showwarning('Production Settings Open', 'Save or cancel Production Range Settings before starting a test.',parent=self.range_dialog)
            self.range_dialog.lift()
            return
        if self.production_info:
            d=self.production_info['settings']['DEVICE']
            if self.host.get().strip()!=d['ROUTER_IP'] or self.fw.get().strip()!=d['APPROVED_FW']:
                messagebox.showerror('Active Lot Mismatch','Router IP / Approved FW differs from active TXT lot. Reactivate lot or restore fields.');return
        if not self.host.get().strip():
            messagebox.showwarning('Missing input','Router IP is required.');return
        if not self.operator.get().strip():
            messagebox.showwarning('Operator Required','Enter Operator before starting FQC inspection.');return
        try:password=get_password()
        except Exception as exc:messagebox.showerror('Credential Error',str(exc));return
        if not password:
            messagebox.showwarning('Credential Missing','Use Maintenance > Set Router Credential first.');return
        scans={'sn':self.sn.get().strip(),'mac':self.label_mac.get().strip(),'gpon':self.label_gpon.get().strip()}
        if not all(scans.values()):
            messagebox.showwarning('Missing scans','Scan SN, MAC and GPON SN before starting.');return
        self.phone_led_result='NOT TESTED'
        initial=self.led_confirm('STEP 1 / 2 - INITIAL LED CHECK',
            'Before connecting fiber (DUT boot completed):\n'
            'Power: green ON\nPhone: OFF\n10G LAN: blue ON (per qualified link)\nPON: red blinking\n\n'
            'Visually inspect all LEDs, then select PASS or FAIL.')
        if initial=='CANCEL':return
        functional='NOT TESTED'
        if initial=='PASS':
            functional=self.led_confirm('STEP 2 / 2 - FUNCTIONAL LED CHECK',
                '1. Pick up telephone handset: Phone LED green blinking.\n'
                '2. Connect fiber to the OLT. Wait for PON registration.\n'
                '3. When registered (O5), PON LED must be green solid.\n'
                '4. Power LED must be GREEN solid.\n\n'
                'Inspect both LEDs. The software will independently check O5.')
            if functional=='CANCEL':return
        self.btn.configure(state='disabled');self.status.set('TESTING...' if initial=='PASS' and functional=='PASS' else 'LED FAIL')
        self.status_banner.configure(bg='#FACC15',fg='#4A3400')
        self.tree.delete(*self.tree.get_children())
        self.set_failure_summary([])
        import copy
        active=copy.deepcopy(self.production_info)
        values=(self.host.get().strip(),self.user.get().strip(),password,scans,self.fw.get().strip(),self.operator.get().strip(),initial,functional,active,self.phone_led_result)
        threading.Thread(target=self.work,args=values,daemon=True).start()
    def work(self,host,user,password,scans,fw,operator,initial,functional,production=None,phone_led=None):
        stamp=dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f');directory=ROOT/stamp;client=None
        try:logger=make_logger(directory)
        except OSError as exc:
            self.q.put(('error','Cannot write Records next to EXE: '+str(exc),[],str(directory)));return
        try:
            if production:
                logger.info('ACTIVE LOT %s, TXT sha256=%s',production['lot_id'],production['sha256'])
            logger.info('START router=%s mode=READ_ONLY LED_INITIAL=%s LED_FUNCTIONAL=%s',host,initial,functional)
            if initial!='PASS' or functional!='PASS':
                rows=[{'item':'LED Initial','expected':'Initial LED visual check','actual':initial,'result':initial},
                      {'item':'LED Functional','expected':'Phone green blink / PON green solid / Power green solid at O5','actual':functional,
                       'result':functional if functional=='FAIL' else 'INFO'},
                      {'item':'FXS','expected':'Phone LED green blinking (off-hook)','actual':'Operator: '+str(phone_led or 'NOT TESTED'),'result':'FAIL' if phone_led=='FAIL' else 'SKIP'}]
                overall='FAIL';details={'label_scans':scans,'led_initial':initial,'led_functional':functional}
                logger.info('LED check FAIL; HTTP automatic testing SKIPPED')
            else:
                def safe_debug(msg):
                    msg=re.sub(r'(?i)(password|cookie|csrf|token|authorization)([^\s]*)',r'[REDACTED]',str(msg))
                    logger.debug(msg)
                client=Inspector(host,safe_debug)
                logger.info('LED checks PASS; HTTP login and read-only checks started')
                try:config=range_values(production) if production else load_range(ROOT/CONFIG_NAME)
                except Exception as exc:
                    raise ValueError('Invalid approved production range: '+str(exc)) from exc
                dupe=check_duplicate(ROOT,scans['sn'],scans['mac'])
                overall,rows,details=client.run(user,password,scans,fw,initial,functional,range_config=config,duplicate_result=dupe,phone_led=phone_led)
                details['production_range']=config or 'NOT CONFIGURED'
            details['led_initial']=initial;details['led_functional']=functional;details['phone_led']=phone_led
            details['production_data']=production
            if production:logger.info('PRODUCTION MO=%s sha256=%s',production['lot_id'],production['sha256'])
            for row in rows:logger.info('TEST %s | expected=%s | actual=%s | result=%s',row['item'],row['expected'],row['actual'],row['result'])
            save_record(directory,overall,rows,details,scans['sn'],operator,scans)
            try:
                appended=sync_master(ROOT)
                logger.info('MASTER SYNC success appended=%s',appended)
                displayed=overall
            except Exception as exc:
                logger.warning('MASTER SYNC PENDING: %s',exc)
                displayed=overall+' | MASTER PENDING'
            logger.info('END result=%s records=%s',overall,directory)
            self.q.put(('ok',displayed,rows,str(directory)))
        except Exception as exc:
            logger.exception('RUN ERROR (%s)',type(exc).__name__)
            (directory/'test.log').write_text('ERROR: inspection did not complete\n',encoding='utf-8')
            self.q.put(('error',type(exc).__name__+': '+str(exc),[],str(directory)))
        finally:
            if client:client.close()
    def set_failure_summary(self, rows, error_message=''):
        problems=[r for r in rows if r.get('result') in ('FAIL','ERROR')]
        lines=[f"{r['item']} | Expected: {r['expected']} | Actual: {r['actual']} | {r['result']}" for r in problems]
        if error_message: lines.insert(0,'ERROR: '+error_message)
        if not lines:lines=['No failed items.']
        self.failure_text.configure(state='normal')
        self.failure_text.delete('1.0','end');self.failure_text.insert('1.0','\n'.join(lines))
        self.failure_text.configure(state='disabled')
    @staticmethod
    def format_status(status,rows,kind='ok'):
        if kind=='error':return 'FQC ERROR | '+status[:140]
        base=status.split(' | MASTER PENDING')[0].strip()
        failures=[r for r in rows if r.get('result') in ('FAIL','ERROR')]
        if failures:
            if len(failures)==1:
                r=failures[0]
                return f"FQC FAIL | {r['item']}: {r['actual']} | Spec: {r['expected']}"[:190]
            return f'FQC FAIL | {len(failures)} Failed Items | See Failure Summary'
        if base=='PASS':return 'FQC PASS | All Required Checks Passed'
        if base=='REVIEW':return 'FQC REVIEW | Pending Items: '+', '.join(r['item'] for r in rows if r.get('result')=='REVIEW')[:125]
        return 'FQC '+base

    def poll(self):
        while not self.q.empty():
            kind,status,rows,path=self.q.get()
            if kind in ('sync','sync_error'):
                if kind=='sync':messagebox.showinfo('Master Sync','New rows appended: '+status)
                else:messagebox.showwarning('Master Sync Failed','Close Master Excel and retry.\n'+status)
                continue
            self.tree.delete(*self.tree.get_children())
            first_failure=None
            for r in rows:
                item_id=self.tree.insert('', 'end',values=tuple(r[k] for k in ('item','expected','actual','result')),tags=(r['result'],))
                if first_failure is None and r.get('result') in ('FAIL','ERROR'):first_failure=item_id
            if first_failure is not None:
                self.tree.see(first_failure);self.tree.selection_set(first_failure)
            self.set_failure_summary(rows,status if kind=='error' else '')
            self.last_run_dir=path
            self.status.set(self.format_status(status,rows,kind));self.btn.configure(state='normal')
            self.record_note.set('Record Saved: '+Path(path).name+'   |   Full path: Maintenance > Open Last Run Logs')
            kind_color=('FAIL' if status.startswith('FAIL') else 'ERROR' if kind=='error' or status.startswith('ERROR') else 'REVIEW' if status.startswith('REVIEW') else 'PASS' if status.startswith('PASS') else 'READY')
            background={'FAIL':'#B91C1C','ERROR':'#7F1D1D','PASS':'#15803D','REVIEW':'#B45309','READY':'#DDEBFF'}[kind_color]
            self.status_banner.configure(bg=background,fg='white' if kind_color!='READY' else '#153C82')
            if kind=='error':messagebox.showerror('Inspection Error',status+'\n\nLogs: '+path)
        self.root.after(100,self.poll)

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()
