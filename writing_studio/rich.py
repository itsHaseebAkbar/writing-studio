"""Native script editor and portable formatted-document rendering."""
import html
import re
import tkinter as tk
from tkinter import font, ttk
from writing_studio.theme import BODY, DISPLAY, MONO, SELECT
from writing_studio.ui import BG, SURFACE, FIELD, INK, MUTED, BORDER, ACCENT, caption, button, focus_surface

INLINE=('bold','italic','underline')
ALIGN=('center','right','justify')
TAGS=INLINE+ALIGN
LIST=re.compile(r'^(\s*)([-*]|\d+[.)])\s+')

def valid_formatting(record):
    values=record.get('formatting',{})
    if not isinstance(values,dict):return False
    length=len(record['body'])
    return all(k in TAGS and isinstance(v,list) and all(
        isinstance(p,list) and len(p)==2 and type(p[0]) is int and type(p[1]) is int and 0<=p[0]<p[1]<=length
        for p in v) for k,v in values.items())

def reference_context(source, separator='\n'):
    metadata = [f'{label}: {source[key]}' for key,label in
                (('authors','Authors'),('date','Date'),('publisher','Publisher'),('doi','DOI'))
                if source.get(key)]
    if source.get('researchSourceId') and source.get('type'):
        metadata.append('Type: '+source['type'])
    return separator.join(v for v in (*metadata,source.get('url',''),source.get('notes','')) if v).strip()


def html_document(title,body,styles,description='',notes='',sources=()):
    """Standalone, escaped export: the script never becomes executable markup."""
    escape=html.escape
    def format_line(a,b):
        edges={a,b}
        for k in INLINE:
            for left,right in styles.get(k,[]):
                if left<b and right>a:edges.update((max(left,a),min(right,b)))
        cuts=sorted(edges)
        tags={'bold':'strong','italic':'em','underline':'u'}
        pieces=[]
        for left,right in zip(cuts,cuts[1:]):
            piece=escape(body[left:right])
            for k in INLINE:
                if any(lo<=left<hi for lo,hi in styles.get(k,[])):
                    tag=tags[k];piece=f'<{tag}>{piece}</{tag}>'
            pieces.append(piece)
        return ''.join(pieces)
    rows=[]; offset=0; active_list=None
    def finish_list():
        nonlocal active_list
        if active_list:rows.append(f'</{active_list}>');active_list=None
    for line in body.splitlines(keepends=True):
        visible=line.rstrip('\n\r')
        end=offset+len(visible)
        align=next((k for k in ALIGN if any(a<=offset<b for a,b in styles.get(k,[]))),'left')
        style=f' style="text-align:{align}"'
        marker=LIST.match(visible)
        if marker:
            kind='ul' if marker.group(2) in ('-','*') else 'ol'
            if active_list!=kind:
                finish_list();active_list=kind
                start=int(marker.group(2)[:-1]) if kind=='ol' else 1
                rows.append(f'<ol start="{start}">' if kind=='ol' else '<ul>')
            rows.append('<li'+style+'>'+format_line(offset+marker.end(),end)+'</li>')
        else:
            finish_list()
            cue=re.match(r'^>\s*(?:Sound|Visuals|Notes):\s*',visible,re.I)
            head=re.match(r'^#{1,6}\s+',visible)
            if cue:rows.append('<blockquote'+style+'>'+format_line(offset+visible.index('>')+1,end)+'</blockquote>')
            elif head:rows.append('<h2'+style+'>'+format_line(offset+head.end(),end)+'</h2>')
            elif visible.strip():
                # Single newlines in a voiceover can be intentional line breaks.
                rows.append('<p'+style+'>'+format_line(offset,end)+'</p>')
            else:rows.append('<div class="space"></div>')
        offset+=len(line)
    finish_list()
    extra=(f'<h2>Working notes</h2><div class="notes">{escape(notes)}</div>' if notes.strip() else '')
    if sources:
        extra+='<h2>Sources</h2><dl>'+''.join(
            '<dt>'+escape(s['title'] or 'Source')+'</dt><dd class="notes">'+escape(reference_context(s))+'</dd>'
            for s in sources)+'</dl>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
      f'<title>{escape(title)}</title><style>body{{margin:0;background:#f1f1ef;color:#1d2430;font:17px/1.65 Georgia,serif}}'
      'main{max-width:42rem;margin:4rem auto;padding:3rem clamp(1rem,6vw,5rem);background:#fff}h1,h2,dt{font-family:system-ui}'
      'h1{font-size:2.6rem;line-height:1.05}p{margin:.18rem 0;white-space:pre-wrap}blockquote{border-left:3px solid #12967b;'
      'padding-left:1rem;color:#4c5e67}.notes,li{white-space:pre-wrap}.description{color:#526470;margin-bottom:2rem}.space{height:.6em}'
      '@media print{body{background:#fff}main{padding:0;margin:0;max-width:none}}</style></head><body><main>'
      f'<h1>{escape(title)}</h1><p class="description">{escape(description)}</p>'+
      ''.join(rows)+extra+'</main></body></html>')

class ScriptEditor(tk.Frame):
    def __init__(self,parent,body,styles,changed):
        super().__init__(parent,bg=SURFACE,highlightthickness=1,highlightbackground=BORDER)
        self.changed=changed
        self.pending=None
        self.refresh_job=None
        self.paper=tk.Frame(self,bg=FIELD)
        self.toolbar=tk.Frame(self,bg=SURFACE,padx=9,pady=7)
        self.toolbar.pack(fill='x')
        self.paper.pack(fill='both',expand=True,padx=1,pady=(0,1))
        self.notice=caption(self,'Script',9,MUTED,SURFACE,family=MONO,anchor='w',padx=12,pady=4)
        self.notice.pack(fill='x',side='bottom')
        self.text=tk.Text(self.paper,font=(BODY,13),bg=FIELD,fg=INK,insertbackground=ACCENT,
            selectbackground=SELECT,selectforeground=INK,exportselection=False,undo=True,wrap='word',
            bd=0,highlightthickness=0,padx=26,pady=19,spacing1=3,spacing3=4,height=12)
        sb=ttk.Scrollbar(self.paper,orient='vertical',command=self.text.yview)
        sb.pack(side='right',fill='y');self.text.configure(yscrollcommand=sb.set)
        self.text.pack(fill='both',expand=True)
        self.text.insert('1.0',body)
        self.text.edit_reset();self.text.edit_modified(False)
        self.fonts=(font.Font(self,family=BODY,size=13,weight='bold'),
                    font.Font(self,family=BODY,size=13,slant='italic'),
                    font.Font(self,family=BODY,size=13,weight='bold',slant='italic'))
        for key,f in zip(('_weight','_slant','_both'),self.fonts):
            self.text.tag_configure(key,font=f)
        self.text.tag_configure('underline',underline=True)
        self.text.tag_configure('center',justify='center')
        self.text.tag_configure('right',justify='right')
        self.text.tag_configure('justify',justify='left')
        self.text.tag_raise('sel')
        self.apply(body,styles)
        for label,action in (
                ('Bold',lambda:self.toggle('bold')),('Italic',lambda:self.toggle('italic')),('Underline',lambda:self.toggle('underline')),
                ('Align left',lambda:self.align('left')),('Align center',lambda:self.align('center')),
                ('Align right',lambda:self.align('right')),('Justify',lambda:self.align('justify')),
                ('Bulleted list',lambda:self.make_list(False)),('Numbered list',lambda:self.make_list(True)),
                ('Clear formatting',self.clear)):
            button(self.toolbar,label,action).pack(side='left',padx=(0,3))
        focus_surface(self.text,self,BORDER)
        self.text.bind('<<Modified>>',self.modified)
        self.text.bind('<Control-b>',lambda e:self.shortcut('bold'))
        self.text.bind('<Control-i>',lambda e:self.shortcut('italic'))
        self.text.bind('<Control-u>',lambda e:self.shortcut('underline'))
        self.text.bind('<Return>',self.continue_list)
        self.text.bind('<Button-3>',lambda e:'break')
        for ev in ('<Left>','<Right>','<Up>','<Down>','<Button-1>'):
            self.text.bind(ev,lambda _:self.reset_typing(),add='+')

    def shortcut(self,key):
        self.toggle(key);return 'break'

    def reset_typing(self):
        self.pending=None

    def index_at(self,body,offset):
        # Tk's Windows build counts UTF-16 units within a line; line/column avoids cross-line movement ambiguities.
        before=body[:offset]
        line=before.count('\n')+1
        segment=before.rsplit('\n',1)[-1]
        column=int(self.tk.call('string','length',segment))
        return f'{line}.{column}'

    def apply(self,body,styles):
        for k in TAGS:
            for a,b in styles.get(k,[]):
                if 0<=a<b<=len(body):
                    self.text.tag_add(k,self.index_at(body,a),self.index_at(body,b))
        # Tk alignment is per display paragraph: include its newline even when an edit extended the original.
        self._fonts()

    def bounds(self):
        r=self.text.tag_ranges('sel')
        return tuple(map(str,r)) if r else None

    def lines(self):
        selection=self.bounds()
        a,b=selection or ('insert','insert')
        start=int(self.text.index(a).split('.')[0]);end=int(self.text.index(b).split('.')[0])
        if selection and self.text.index(b).endswith('.0') and end>start:end-=1
        return range(start,end+1)

    def styles(self):
        result={}
        for k in TAGS:
            idx=self.text.tag_ranges(k)
            ranges=[]
            for a,b in zip(idx[::2],idx[1::2]):
                left=len(self.text.get('1.0',a));right=len(self.text.get('1.0',b if self.text.compare(b,'<','end-1c') else 'end-1c'))
                if left<right:ranges.append([left,right])
            if ranges:result[k]=ranges
        return result

    def _fonts(self):
        for k in ('_weight','_slant','_both'):self.text.tag_remove(k,'1.0','end')
        edges={}
        for k in ('bold','italic'):
            i=self.text.tag_ranges(k)
            for a,b in zip(i[::2],i[1::2]):
                for pos,delta in ((str(a),1),(str(b),-1)):
                    t=tuple(map(int,pos.split('.')));edges.setdefault(t,[]).append((k,delta))
        state={'bold':0,'italic':0};prior=None
        for point,delta in sorted(edges.items()):
            pos=f'{point[0]}.{point[1]}'
            tag='_both' if all(state.values()) else '_weight' if state['bold'] else '_slant' if state['italic'] else None
            if prior is not None and tag:self.text.tag_add(tag,prior,pos)
            for k,d in delta:state[k]+=d
            prior=pos

    def commit(self):
        self._fonts()
        self.changed(self.text.get('1.0','end-1c'),self.styles())

    def modified(self,_):
        if not self.text.edit_modified():return
        self.text.edit_modified(False)
        if self.pending is not None and self.text.compare('writing_typing','<','insert'):
            for k in INLINE:
                if k in self.pending:self.text.tag_add(k,'writing_typing','insert')
                else:self.text.tag_remove(k,'writing_typing','insert')
            self.text.mark_set('writing_typing','insert')
        self.commit()

    def toggle(self,k):
        r=self.bounds()
        if r:
            a,b=r
            if k in self.text.tag_names(a):self.text.tag_remove(k,a,b)
            else:self.text.tag_add(k,a,b)
            self.pending=None;self.commit()
        else:
            if self.pending is None:self.pending=set(self.text.tag_names('insert')) & set(INLINE)
            self.pending.symmetric_difference_update({k})
            self.text.mark_set('writing_typing','insert');self.text.mark_gravity('writing_typing','left')
            self.notice.config(text='Typing style: '+(', '.join(sorted(self.pending)) or 'regular'))
        self.text.focus_set()

    def align(self,k):
        self.pending=None
        for line in self.lines():
            a,b=f'{line}.0',f'{line+1}.0'
            for tag in ALIGN:self.text.tag_remove(tag,a,b)
            if k!='left':self.text.tag_add(k,a,b)
        self.notice.config(text='Justification appears in Document → Formatted preview and HTML.' if k=='justify' else 'Script')
        self.commit();self.text.focus_set()

    def make_list(self,numbered):
        self.pending=None
        points=list(self.lines());counter=sum(1 for line in points if self.text.get(f'{line}.0',f'{line}.end').strip())
        self.text.edit_separator()
        for line in reversed(points):
            a,b=f'{line}.0',f'{line}.end'
            value=self.text.get(a,b)
            if not value.strip() and len(points)>1:continue
            old=LIST.match(value)
            if old:self.text.delete(a,f'{a}+{old.end()}c')
            self.text.insert(a,f'{max(1,counter)}. ' if numbered else '- ')
            counter-=1
        self.text.edit_separator();self.commit();self.text.focus_set()

    def continue_list(self,_):
        if self.bounds():return
        a=self.text.index('insert linestart')
        old=LIST.match(self.text.get(a,'insert lineend'))
        if not old:return
        value=self.text.get(a,'insert lineend')
        if not value[old.end():].strip():
            self.text.delete(a,'insert lineend');return 'break'
        if self.text.compare('insert','!=','insert lineend'):return
        n=old.group(2)
        self.text.insert('insert','\n'+old.group(1)+('- ' if n in ('-','*') else f'{int(n[:-1])+1}. '))
        return 'break'

    def clear(self):
        selection=self.bounds()
        a,b=selection or ('1.0','end')
        for tag in INLINE:self.text.tag_remove(tag,a,b)
        if selection:
            a=self.text.index(a+' linestart')
            b=self.text.index(b+('' if b.endswith('.0') else ' lineend +1c'))
        for tag in ALIGN:self.text.tag_remove(tag,a,b)
        self.pending=None;self.commit();self.text.focus_set()


def open_preview(parent,title,body,styles):
    """Read-only native page preview. Justify stretches wrapped lines, not their final line."""
    popup=tk.Toplevel(parent)
    popup.title('Document preview')
    popup.configure(bg=BG)
    popup.geometry('850x680')
    top=tk.Frame(popup,bg=BG,padx=18,pady=10);top.pack(fill='x')
    caption(top,title,13,INK,BG,True).pack(side='left')
    button(top,'Close preview',popup.destroy).pack(side='right')
    page=tk.Frame(popup,bg=BG);page.pack(fill='both',expand=True,padx=18,pady=(0,18))
    canvas=tk.Canvas(page,bg=BG,highlightthickness=1,highlightbackground=BORDER)
    scroll=ttk.Scrollbar(page,orient='vertical',command=canvas.yview)
    scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
    canvas.configure(yscrollcommand=scroll.set)
    canvas.bind('<MouseWheel>',lambda event:canvas.yview_scroll(int(-event.delta/120),'units'))
    canvas.bind('<Button-3>',lambda _:'break')
    faces={(b,i):font.Font(popup,family=BODY,size=13,weight='bold' if b else 'normal',slant='italic' if i else 'roman')
           for b in (False,True) for i in (False,True)}
    cover=font.Font(popup,family=DISPLAY,size=23,weight='bold')
    def runs(a,b):
        edges={a,b}
        for k in INLINE:
            for left,right in styles.get(k,[]):
                if left<b and right>a:edges.update((max(left,a),min(right,b)))
        cuts=sorted(edges)
        for left,right in zip(cuts,cuts[1:]):
            active=tuple(any(lo<=left<hi for lo,hi in styles.get(k,[])) for k in INLINE)
            face=faces[active[:2]]
            piece=body[left:right]
            yield piece,face,active[2],face.measure(piece)
    def render(event=None):
        canvas.delete('all')
        actual=canvas.winfo_width()
        if actual<30:return
        width=max(140,min(635,actual-72));margin=max(18,(actual-width)//2)
        y=35
        canvas.create_text(margin,y,text=title,width=width,anchor='nw',font=cover,fill=INK)
        heading=canvas.bbox('all');y=(heading[3] if heading else y+38)+24
        offset=0; gap=faces[(False,False)].measure(' ')
        step=faces[(False,False)].metrics('linespace')+5
        for line in body.splitlines(keepends=True):
            paragraph=line.rstrip('\r\n')
            align=next((k for k in ALIGN if any(a<=offset<b for a,b in styles.get(k,[]))),'left')
            words=[]
            for word in re.finditer(r'\S+',paragraph):
                parts=list(runs(offset+word.start(),offset+word.end()))
                words.append((parts,sum(x[3] for x in parts)))
            lines=[];row=[];used=0
            for parts,measure in words:
                required=measure+(gap if row else 0)
                if row and used+required>width:
                    lines.append((row,used));row=[];used=0
                used+=measure+(gap if row else 0);row.append((parts,measure))
            if row:lines.append((row,used))
            if not lines:y+=step*.55
            for n,(row,total) in enumerate(lines):
                x=margin+((width-total)/2 if align=='center' else width-total if align=='right' else 0)
                spacing=gap
                if align=='justify' and n<len(lines)-1 and len(row)>1:
                    spacing+=(width-total)/(len(row)-1)
                for parts,measure in row:
                    for piece,face,underline,extent in parts:
                        canvas.create_text(x,y,text=piece,anchor='nw',font=face,fill=INK)
                        if underline:canvas.create_line(x,y+step-7,x+extent,y+step-7,fill=INK)
                        x+=extent
                    x+=spacing
                y+=step
            offset+=len(line)
        canvas.configure(scrollregion=(0,0,actual,y+30))
    canvas.bind('<Configure>',render)
    popup.after_idle(render)
    return popup
