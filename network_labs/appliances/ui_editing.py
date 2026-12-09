"""The workbench's topology editing: the edit mode, moving devices, adding devices and cables. A mixin of ui.ApplianceWindow."""
import json
import tkinter as tk
from tkinter import filedialog, ttk
from .spec import validate
from . import topology_edit
from .ui_bridge import public_topology


class TopologyEditing:
    def set_edit_mode(self,mode):
        if self.pending:
            return
        self.edit_mode=mode
        self.panning=False
        self.tool_mode.set('cable' if mode=='cable' else 'select')
        self.cable_source=None
        self.dragging=None
        self.canvas.configure(cursor='crosshair' if mode=='cable' else '')
        cable='Câbler : cliquer deux équipements (Ctrl+clic sur le second pour choisir les ports).'
        self.note.set(cable if mode=='cable' else 'Double-clic sur un équipement : son terminal · clic droit sur un câble : le retirer.')

    def editing_spec(self):
        if self.pending:
            raise ValueError('Attendre la fin de l’opération native.')
        spec=self.manifest()
        if public_topology(spec)!=self.graph:
            raise ValueError('Le brouillon JSON diffère du dessin. Valider / plan avant une édition graphique.')
        return spec

    def commit_edit(self,spec):
        spec=validate(spec)
        self.editor.delete('1.0','end')
        self.editor.insert('1.0',json.dumps(spec,indent=2))
        self.draw(public_topology(spec))
        self.observation.set('Brouillon modifié · état runtime non observé.')
        self.note.set('Brouillon uniquement : enregistrer, puis arrêter / redémarrer pour appliquer. Aucun réseau actif modifié.')
        self.tabs.select(self.topology_tab)

    def node_pressed(self,event,name):
        if getattr(event,'state',0)&1:
            return self.begin_pan(event)
        self.choose_node(name)
        self.canvas.focus_set()
        if self.pending:
            return
        if self.edit_mode=='cable':
            if self.cable_source is None:
                self.cable_source=name
                self.note.set('Choisir le deuxième équipement après '+name+'.')
            elif self.cable_source!=name:
                # Ctrl-click chooses the ports; a plain click takes the first free ones.
                first,self.cable_source=self.cable_source,None
                if getattr(event,'state',0)&4:
                    self.connect_dialog(first,name)
                else:
                    self.auto_connect(first,name)
            return
        self.drag_moved=False
        self.dragging=(name,self.canvas.canvasx(event.x),self.canvas.canvasy(event.y))

    def drag_node(self,event):
        if self.panning:
            return self.pan_motion(event)
        if self.pending or not self.dragging:
            return
        name,x,y=self.dragging
        xx=self.canvas.canvasx(event.x)
        yy=self.canvas.canvasy(event.y)
        if abs(xx-x)+abs(yy-y)>1 and not self.drag_moved:
            self.drag_moved=True
            self.start_rubber_bands(name)
        self.canvas.move('node:'+name,xx-x,yy-y)
        self.dragging=(name,xx,yy)
        if self.drag_moved:
            self.drag_centre=(self.drag_centre[0]+xx-x,self.drag_centre[1]+yy-y)
            for item,(px,py) in self.rubber_bands:
                self.canvas.coords(item,*self.drag_centre,px,py)

    def start_rubber_bands(self,name):
        """While a device is dragged its cables (with their labels and lights) step aside, and straight lines to its
        neighbours and its Internet cloud follow it: two coordinates a move, where redrawing the routed cables would take
        the whole drawing. The drop draws them again."""
        zoom=self.zoom
        point=lambda node:tuple(c*zoom for c in self.drawn_positions[node])
        self.drag_centre=point(name)
        ends=[]
        for index,(a,b) in enumerate(self.graph['links']):
            if name in (a[0],b[0]):
                self.canvas.itemconfigure('link:'+str(index),state='hidden')
                peer=b[0] if a[0]==name else a[0]
                if peer!=name and peer in self.drawn_positions:
                    ends.append(point(peer))
        self.canvas.itemconfigure('exit-line:'+name,state='hidden')
        ends+=[(cx*zoom,cy*zoom) for (node,_),(cx,cy) in getattr(self,'exit_points',{}).items() if node==name]
        from .design import CANVAS
        self.rubber_bands=[(self.canvas.create_line(*self.drag_centre,px,py,fill=CANVAS['link'],width=2,tags=('rubber-band',)),(px,py))
                           for px,py in ends]
        self.canvas.tag_lower('rubber-band','node')

    def drop_node(self,event):
        if self.panning:
            return self.end_pan(event)
        if not self.dragging:
            return
        name,_,_=self.dragging
        self.dragging=None
        self.rubber_bands=[]
        if not self.drag_moved:
            return
        box=self.canvas.coords(self.node_shapes[name])
        # Box centre minus the device origin: (-40+68)/2 for hosts, (-68+40)/2 for chassis (the tiles' boxes in draw()).
        offset=14 if next(n for n in self.graph['nodes'] if n['name']==name)['role']=='host' else -14
        self.positions[name]=(max(50,(min(box[::2])+max(box[::2]))/(2*self.zoom)),max(60,
                                                                                      (min(box[1::2])+max(box[1::2]))/(2*self.zoom)-offset))
        self.drag_moved=False
        waiting=getattr(self,'draw_after_drag',None)  # a lab's answer that came during the drag
        self.draw(*(waiting or (self.graph,self.states)),panel=waiting is not None)  # a move alone: the panel stays as is

    def add_device_dialog(self,role='host',model=None):
        server=role=='server'
        if server:
            role='host'
        try:
            spec=self.editing_spec()
        except (ValueError,TypeError,KeyError) as error:
            self.error(error)
            return
        win=tk.Toplevel(self.window)
        win.title('Ajouter un équipement Linux natif')
        win.transient(self.window.winfo_toplevel())
        form=ttk.Frame(win,padding=14)
        form.pack(fill='both',expand=True)
        values={}
        rootfs=next((n['rootfs'] for n in spec['nodes'] if n['runtime']=='oci'),'')
        vm=next((n for n in spec['nodes'] if n['runtime']=='firecracker'),{})
        prefix='SRV' if server else {'host':'PC','switch':'SW','router':'R','firewall':'FW'}[role]
        used={n['name'] for n in spec['nodes']}
        suggested=next(prefix+str(i) for i in range(1,258) if prefix+str(i) not in used)
        default_ports={'host':'1','switch':'8','router':'3','firewall':'2'}[role]
        runtime_default='firecracker' if vm and not rootfs else 'oci'
        if model:
            from .native_models import default_ports as model_ports,model_info
            default_ports=str(model_ports(model,runtime_default))
        rows=[('name','Nom',suggested),('role','Rôle',role),('rootfs','Rootfs Linux',rootfs),
              ('ports','Nombre de ports',default_ports),('address','IPv4 eth0 / CIDR (facultatif)',''),
              ('runtime','Exécution',runtime_default),
              ('kernel','Noyau micro-VM',vm.get('kernel','')),('disk','Disque micro-VM',vm.get('disk',''))]
        choices={'role':('host','switch','router','firewall'),'runtime':('oci','firecracker')}
        for row,(key,title,initial) in enumerate(rows):
            ttk.Label(form,text=title).grid(row=row,column=0,sticky='w',pady=5)
            value=tk.StringVar(value=initial)
            values[key]=value
            if key in choices:
                field=ttk.Combobox(form,textvariable=value,values=choices[key],state='readonly',
                                   style='Native.TCombobox',font=(self.font,9))
            else:
                field=ttk.Entry(form,textvariable=value,width=38,style='Native.TEntry',font=(self.font,9))
            field.grid(row=row,column=1,sticky='ew',padx=8)
        def browse():
            path=filedialog.askdirectory(parent=win,title='Rootfs Linux')
            if path:
                values['rootfs'].set(path)
        ttk.Button(form,text='Parcourir…',command=browse,style='Native.TButton').grid(row=2,column=2)
        hint=('Linux natif · pare-feu : trafic transitant bloqué par défaut.\n'
              'Micro-VM : 1 à 16 ports, une IPv4/préfixe par port séparées par des virgules, ou « dhcp ».')
        if model:
            info=model_info(model)
            win.title('Ajouter · '+info['brand']+' '+info['model'])
            hint=(f"Modèle {info['brand']} · {info['model']} : nom, ports ({', '.join(info['ports'][:3])}…) et présentation.\n"
                  'Le nœud exécute Linux (conteneur ou micro-VM) ; ce n’est pas le système du constructeur.\n'+hint)
        ttk.Label(form,text=hint).grid(row=8,column=0,columnspan=3,pady=8)
        def apply():
            try:
                current=self.editing_spec()
                field=lambda key:values[key].get().strip()
                if not field('ports').isdecimal():
                    raise ValueError(f'Ports « {field("ports")} » : un nombre entier, de 1 à 16.')
                if field('runtime')=='firecracker':
                    result=topology_edit.add_microvm_node(current,name=field('name'),role=field('role'),kernel=field('kernel'),
                                                          disk=field('disk'),ports=int(field('ports')),addresses=field('address'),
                                                          model=model if field('role')==role else None)
                else:
                    firewall={'default':'drop','stateful':True,'rules':[]} if field('role')=='firewall' else None
                    result=topology_edit.add_node(current,name=field('name'),role=field('role'),rootfs=field('rootfs'),
                                                  address=field('address'),ports=int(field('ports')),firewall=firewall,
                                                  model=model if field('role')==role else None)
                self.commit_edit(result)
                self.choose_node(field('name'))
                win.destroy()
            except (ValueError,TypeError,KeyError) as error:self.error(error)
        ttk.Button(form,text='Ajouter au brouillon',command=apply,style='Native.Primary.TButton').grid(row=9,column=1,sticky='e')
        ttk.Button(form,text='Annuler',command=win.destroy,style='Native.TButton').grid(row=9,column=0)

    def connect_dialog(self,first,second):
        try:
            spec=self.editing_spec()
            choices=[topology_edit.free_ports(spec,name) for name in (first,second)]
            additions={}
            for index,name in enumerate((first,second)):
                if not choices[index]:
                    additions[name]=topology_edit.next_port(spec,name)
                    choices[index]=[additions[name]]
        except (ValueError,TypeError,KeyError) as error:
            self.error(error)
            return
        win=tk.Toplevel(self.window)
        win.title('Connecter un câble')
        win.transient(self.window.winfo_toplevel())
        form=ttk.Frame(win,padding=14)
        form.pack()
        ports=[]
        for row,(name,available) in enumerate(zip((first,second),choices)):
            ttk.Label(form,text=name+(' · nouveau port' if name in additions else '')).grid(row=row,column=0,pady=6)
            var=tk.StringVar(value=available[0])
            ports.append(var)
            ttk.Combobox(form,textvariable=var,values=available,state='readonly',style='Native.TCombobox',font=(self.font,9)).grid(row=row,
                    column=1,padx=8)
        def apply():
            try:
                draft=self.editing_spec()
                for name,port in additions.items():
                    draft=topology_edit.add_port(draft,name,port)
                self.commit_edit(topology_edit.connect(draft,(first,ports[0].get()),(second,ports[1].get())))
                win.destroy()
            except (ValueError,TypeError,KeyError) as error:self.error(error)
        ttk.Button(form,text='Connecter au brouillon',command=apply,style='Native.Primary.TButton').grid(row=2,column=1,pady=8)
        ttk.Button(form,text='Annuler',command=win.destroy,style='Native.TButton').grid(row=2,column=0)

    def external_dialog(self,name):
        """Join one of the device's ports to this computer: the Internet through NAT, or a bridge (virt-manager VMs)."""
        try:
            spec=self.editing_spec()
            exits={e['port']:e for e in spec.get('external',[]) if e['node']==name}
            choices=topology_edit.free_ports(spec,name)+sorted(exits)
            from .native_models import port_label
            node=next(n for n in spec['nodes'] if n['name']==name)
            labels={port_label(node,p):p for p in choices}  # gi0/0/2 on a Cisco router, as everywhere in the workbench
        except (ValueError,TypeError,KeyError) as error:
            self.error(error)
            return
        if not choices:
            self.error(ValueError(name+' : aucun port libre ; débrancher un câble d’abord.'))
            return
        win=tk.Toplevel(self.window)
        win.title('Vers l’extérieur · '+name)
        win.transient(self.window.winfo_toplevel())
        form=ttk.Frame(win,padding=14)
        form.pack(fill='both',expand=True)
        shown=tk.StringVar(value=next(l for l,p in labels.items() if p==(sorted(exits)[0] if exits else choices[0])))
        chosen=lambda:labels[shown.get()]
        mode=tk.StringVar(value='nat')
        value=tk.StringVar()
        help_text=tk.StringVar()
        ttk.Label(form,text='Port').grid(row=0,column=0,sticky='w',pady=4)
        ttk.Combobox(form,textvariable=shown,values=list(labels),state='readonly',style='Native.TCombobox',
                     font=(self.font,9)).grid(row=0,column=1,sticky='ew',padx=8)
        ttk.Radiobutton(form,text='Internet, par cet ordinateur (NAT)',variable=mode,
                        value='nat').grid(row=1,column=0,columnspan=2,sticky='w')
        ttk.Radiobutton(form,text='Pont sur cet ordinateur (VM virt-manager, GNOME Boxes…)',variable=mode,
                        value='bridge').grid(row=2,column=0,columnspan=2,sticky='w')
        caption=ttk.Label(form)
        caption.grid(row=3,column=0,sticky='w',pady=4)
        ttk.Entry(form,textvariable=value,width=22).grid(row=3,column=1,sticky='ew',padx=8)
        ttk.Label(form,textvariable=help_text,wraplength=380,justify='left').grid(row=4,column=0,columnspan=2,sticky='w',pady=(6,8))
        def refresh(*_):
            current=exits.get(chosen())
            if current and mode.get()==current['mode']:
                value.set(current.get('address') or current.get('bridge'))
            else:
                value.set(topology_edit.next_nat_address(spec) if mode.get()=='nat' else 'nlbr0')
            if mode.get()=='nat':
                caption.configure(text='Adresse de l’ordinateur')
                gateway=value.get().split('/')[0]
                help_text.set(f'Cet ordinateur sert DHCP et DNS sur ce réseau, comme une box : un PC y prend son adresse tout '
                              f'seul (ping 8.8.8.8, tracert, nslookup google.com, lab démarré). Un routeur : une autre adresse du '
                              f'réseau et la route par défaut vers {gateway} ; derrière lui, le réseau sort s’il fait du NAT.')
            else:
                caption.configure(text='Nom du pont')
                help_text.set('Une VM virt-manager ou GNOME Boxes branchée sur ce pont rejoint le lab. VirtualBox et VMware ne '
                              'tournent pas en même temps que le lab (KVM) : convertir leur disque pour virt-manager.')
        shown.trace_add('write',refresh)
        mode.trace_add('write',refresh)
        refresh()
        def apply():
            try:
                self.commit_edit(topology_edit.set_external(self.editing_spec(),name,chosen(),mode.get(),value.get().strip()))
                win.destroy()
            except (ValueError,TypeError,KeyError) as error:self.error(error)
        def remove():
            try:
                self.commit_edit(topology_edit.remove_external(self.editing_spec(),name,chosen()))
                win.destroy()
            except (ValueError,TypeError,KeyError) as error:self.error(error)
        buttons=ttk.Frame(form)
        buttons.grid(row=5,column=0,columnspan=2,sticky='e')
        ttk.Button(buttons,text='Annuler',command=win.destroy,style='Native.TButton').pack(side='left',padx=4)
        if exits:
            ttk.Button(buttons,text='Retirer la sortie',command=remove,style='Native.TButton').pack(side='left',padx=4)
        ttk.Button(buttons,text='Appliquer',command=apply,style='Native.Primary.TButton').pack(side='left',padx=4)
        win.bind('<Return>',lambda event:apply())
        win.bind('<Escape>',lambda event:win.destroy())
        win.apply,win.remove=apply,remove  # what the buttons do, for the keyboard and the tests
        return win

    def delete_selected(self):
        selected=self.nodes.selection()
        if not selected:
            return
        try:
            self.commit_edit(topology_edit.remove_node(self.editing_spec(),selected[0]))
        except (ValueError,TypeError,KeyError) as error:self.error(error)

    def remove_cable(self,a,b):
        try:
            self.commit_edit(topology_edit.disconnect(self.editing_spec(),a,b))
        except (ValueError,TypeError,KeyError) as error:self.error(error)
