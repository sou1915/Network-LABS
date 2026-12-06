"""The workbench's topology canvas: drawing the devices and cables, selection, zoom and pan. A mixin of ui.ApplianceWindow."""
import math
import tkinter as tk

from .soft_widgets import rounded_box
from .reference_theme import MUTED
from .native_models import port_label
from .workspace_art import access_vlans, auto_layout, layout_bounds, networks, firewall_hosts, link_caption, draw_port_labels
from .workspace_art import vlan_groups
from .design import CANVAS, TILE
from . import studio_art
from .ui_bridge import public_topology, validate_topology

# Fonts shrink with the zoom down to 6 points. Below this zoom an 8-point detail (a device's model, a host's address) stops
# shrinking while the drawing does, so the details hide and the names stay.
DETAIL_ZOOM=.69


class TopologyCanvas:
    def refit_topology(self):
        self.topology_id=None
        if self.closed or not getattr(self,'graph',None):
            return
        self.draw(self.graph,self.states)
        if not getattr(self,'view_moved',False):
            self.fit_view()  # the whole lab in view, centred

    def refit_later(self,delay=60):
        """The whole lab in view again once the canvas has its new size: one pending fit at a time, none after closing."""
        self.cancel_refit()
        self.fit_timer=self.window.after(delay,self.run_refit)

    def cancel_refit(self):
        if getattr(self,'fit_timer',None):
            try:
                self.window.after_cancel(self.fit_timer)
            except tk.TclError:
                pass
        self.fit_timer=None

    def run_refit(self):
        self.cancel_refit()  # called directly, it stands for the pending one
        if not self.closed and getattr(self,'graph',None) and not getattr(self,'view_moved',False):
            self.fit_view()

    def resize_graph(self,event=None):
        if hasattr(self,'graph'):
            self.draw(self.graph,self.states)

    def draw(self,graph,states=None,panel=True):
        """The canvas for GRAPH and STATES; with PANEL, the device panel refreshed for the selected device too."""
        if getattr(self,'dragging',None) and getattr(self,'drag_moved',False):
            self.draw_after_drag=(graph,states)  # not under the hand: the drop draws it
            return
        self.draw_after_drag=None
        validate_topology(graph)
        selected=self.nodes.selection()
        previous=selected[0] if selected else None
        destination=self.destination.get()
        self.graph=graph
        self.view_lab=graph['name']
        self.states=states or {}
        self.node_shapes={}
        self.link_shapes={}
        self.canvas.delete('all')
        self.nodes.delete(*self.nodes.get_children())
        self.library.delete(*[n['name'] for n in getattr(self,'library_graph',{}).get('nodes',[]) if self.library.exists(n['name'])])
        self.library_graph=graph
        width=max(600,self.canvas.winfo_width())
        height=max(360,self.canvas.winfo_height())
        spec=None
        members={}
        try:
            candidate=self.manifest()
            if public_topology(candidate)==graph:
                spec=candidate
                members=access_vlans(graph,spec)
        except (ValueError,TypeError,KeyError):pass
        config={n['name']:n for n in spec['nodes']} if spec else {}
        positions=auto_layout(graph,members,width)
        positions.update({name:point for name,point in self.positions.items() if name in positions})
        self.drawn_positions=positions
        # The dotted grid: one dashed line per row, a 2 px dot every 22 px. A canvas item per dot (thousands) made every
        # drawing, and every move while dragging a device, slow: Tk walks all its items to repaint.
        right=int(width/max(.65,self.zoom))+160
        for yy in range(-142,int(height/max(.65,self.zoom))+160,22):
            self.canvas.create_line(-142,yy,right,yy,fill=CANVAS['grid'],width=2,dash=(2,20),tags=('grid',))
        if not graph['nodes']:
            # A blank project says how to begin, as an empty Packet Tracer workspace invites a first device: in the middle
            # of the canvas as it is seen, wrapped when it is narrow (a 960-pixel window).
            seen=max(240,self.canvas.winfo_width())
            self.canvas.create_text(seen/2/self.zoom,height/2-24,text='Cliquer ou glisser un équipement depuis le dock, en bas',
                                    width=seen-48,justify='center',fill=MUTED,font=(self.font,13,'bold'),
                                    tags=('hint',))  # the next steps: ui_guide
        palette=CANVAS['vlans']
        self.vlan_members=members
        captions=[]
        groups=vlan_groups(graph,members)
        for index,(vid,names) in enumerate(groups):
            points=[positions[n] for n in names]
            spread=max(x for x,y in points)-min(x for x,y in points)+104
            # Laid-out sites (tree layout or moved by hand): a box hugs its hosts and never covers a neighbour's.
            span=spread
            middle=(min(x for x,y in points)+max(x for x,y in points))/2
            x1=middle-span/2
            x2=middle+span/2
            # Keep the group inside the canvas, clear of the vertical scrollbar.
            right=width-24
            if x2>right:
                x1,x2=x1-(x2-right),right
            if x1<8:
                x2,x1=x2+(8-x1),8
            y1=min(y for x,y in points)-82
            y2=max(y for x,y in points)+64
            bg,border,ink=palette[index%len(palette)]
            rounded_box(self.canvas,x1,y1,x2,y2,r=16,fill=bg,outline=border,dash=(3,2),tags=('vlan-group',))
            captions.append((x1,y1,x2,bg,ink,vid,networks(graph,names,spec,vid)))
        dmz=firewall_hosts(graph)
        for name in dmz:
            xx,yy=positions[name]
            zone_fill,zone_line,zone_ink=CANVAS['zone']
            rounded_box(self.canvas,xx-58,yy-56,xx+58,yy+62,r=14,fill=zone_fill,outline=zone_line,dash=(3,2),tags=('firewall-zone',))
            zone=self.canvas.create_text(xx-50,yy-46,text='Zone pare-feu',anchor='w',fill=zone_ink,font=(self.font,7,'bold'),
                                         tags=('zone-label',))
            bx1,by1,bx2,by2=self.canvas.bbox(zone)  # on a card of its own: the firewall's cable passes behind it
            card=rounded_box(self.canvas,bx1-3,by1-1,bx2+3,by2+1,r=5,fill=zone_fill,outline='',tags=('zone-label',),
                             scale=self.zoom)
            self.canvas.tag_lower(card,zone)
        graph_nodes={n['name']:n for n in graph['nodes']}
        port_labels=[]
        blocked=set()
        try:
            from .guest_stp import blocked_ports
            if spec:
                blocked=blocked_ports(spec)  # amber link lights: the ports spanning tree blocks
        except (ValueError,KeyError,TypeError):pass
        shut={(n['name'],port) for n in (spec or {}).get('nodes',[]) for port in n.get('shutdown') or []}
        try:
            from .port_guard import model as guarded
            if spec:  # red too: a port that port security or BPDU guard err-disables
                shut|={end for end,state in guarded(spec).items() if state['state']=='err-disabled'}
        except (ValueError,KeyError,TypeError):pass
        parallel={}  # several cables between the same two devices (a redundant link): drawn side by side
        for a,b in graph['links']:
            parallel.setdefault(frozenset((a[0],b[0])),[]).append((a,b))
        # Straight cables, as Packet Tracer draws them: from the edge of one tile to the edge of the other (cables routed
        # at right angles shared their runs and could not be told apart); cables between the same two devices side by side.
        # A port's name shows on demand (show_port_labels): for the selected device, the cable under the pointer, while
        # cabling, or always (⚙). Its subnet sits in the cable's middle.
        half=31  # a 56 px tile and its ring
        # Each device's box (its tile and its title, above a chassis or below a host): a cable's caption keeps out of them.
        boxes=[(x-48,y-40,x+48,y+68) if graph_nodes[n]['role']=='host' else (x-70,y-68,x+70,y+40) for n,(x,y) in positions.items()]
        def free(cx,cy,w,h=16):
            return not any(cx+w/2>b[0] and cx-w/2<b[2] and cy+h/2>b[1] and cy-h/2<b[3] for b in boxes)
        for index,(a,b) in enumerate(graph['links']):
            x,y=positions[a[0]]
            xx,yy=positions[b[0]]
            group=parallel[frozenset((a[0],b[0]))]
            shift=(group.index((a,b))-(len(group)-1)/2)*12
            length=math.hypot(xx-x,yy-y) or 1.
            ux,uy=(xx-x)/length,(yy-y)/length
            reach=half/max(abs(ux),abs(uy),.001)  # to the square tile's edge, whatever the cable's angle
            ax,ay=x+ux*reach-uy*shift,y+uy*reach+ux*shift
            bx,by=xx-ux*reach-uy*shift,yy-uy*reach+ux*shift
            tag='link:'+str(index)
            self.link_shapes[index]=self.canvas.create_line(ax,ay,bx,by,fill=CANVAS['link'],width=2,capstyle='round',
                                                            activefill=CANVAS['link_hover'],activewidth=3,tags=('link',tag))
            self.canvas.tag_bind(tag,'<Button-3>',lambda event,aa=a,bb=b:self.remove_cable(aa,bb))
            self.canvas.tag_bind(tag,'<Enter>',lambda event,i=index:self.hover_link(i))
            self.canvas.tag_bind(tag,'<Leave>',lambda event:self.hover_link(None))
            for endpoint,px,py,sign in ((a,ax,ay,1),(b,bx,by,-1)):
                light=tuple(endpoint)
                if light in blocked or light in shut:  # amber: blocked by spanning tree; red: shutdown
                    colour='#e8a317' if light in blocked else '#d64541'
                    self.dot(px,py,4,colour,CANVAS['light_ring'],('port-light',tag))
                else:
                    self.dot(px,py,2,CANVAS['link_end'],'',('link-end',tag))
                # The port's name a little way along its cable, beside it.
                tx,ty=px+sign*ux*16-uy*10,py+sign*uy*16+ux*10
                port_labels.append(dict(x=tx,y=ty,text=port_label(graph_nodes[endpoint[0]],endpoint[1]),anchor='center',
                                        tags=(tag,'port-names:'+str(index),'ports-of:'+endpoint[0])))
            caption=link_caption(a,b,config)
            if caption:
                # On the cable, where no device's title covers it; else just beside the cable, on whichever side is free.
                w=6*len(caption)+16
                spots=[(share,0) for share in (.5,.4,.6,.3,.7)]+[(share,side*(w/2+10)) for share in (.5,.35,.65) for side in (1,-1)]
                cx,cy=next(((ax+(bx-ax)*s-uy*o,ay+(by-ay)*s+ux*o) for s,o in spots if free(ax+(bx-ax)*s-uy*o,ay+(by-ay)*s+ux*o,w)),
                           ((ax+bx)/2,(ay+by)/2))
                self.link_caption(cx,cy,caption,'center',tag=tag)
        for x1,y1,x2,bg,ink,vid,subnets in captions:
            rounded_box(self.canvas,x1+3,y1+3,x2-3,y1+41,r=9,fill=bg,outline='',scale=self.zoom)
            self.canvas.create_text((x1+x2)/2,y1+14,text=f'VLAN {vid}',fill=ink,font=(self.font,8,'bold'),tags=('vlan-label',))
            self.canvas.create_text((x1+x2)/2,y1+30,text=subnets,fill=MUTED,font=(self.font,7),tags=('detail',))
        for node in graph['nodes']:
            name=node['name']
            x,y=positions[name]
            observed=self.states.get(name,{})
            state=observed.get('status','non observé')
            memory=observed.get('memory')
            tags=('node','node:'+name)
            # The selection box encloses the device and its title (and, for hosts, the captions below).
            host=node['role']=='host'
            box=(x-48,y-40,x+48,y+68) if host else (x-70,y-68,x+70,y+40)
            self.node_shapes[name]=rounded_box(self.canvas,*box,r=16,fill='',outline='',width=1,tags=tags)
            from .native_models import MODELS,label as model_label
            presentation=MODELS[node['model']]['presentation'] if node.get('model') in MODELS else None
            kind='server' if presentation=='server' or name in dmz or name.upper().startswith('SRV') else node['role']
            studio_art.tile(self.canvas,kind,x,y,56,state if state in ('running','stopped') else 'unknown',tags=tags,scale=self.zoom)
            if node['role']=='host':
                self.canvas.create_text(x,y+44,text=name,fill=CANVAS['name'],font=(self.font,9,'bold'),tags=tags)
                ips=[v.split('/')[0] for v in node['interfaces'].values() if v]
                # Under a host: its address (what a lab is about); the model only while it has none.
                caption=', '.join(ips) if ips else (MODELS[node['model']]['model'][:20] if node.get('model') in MODELS
                                                    else 'Linux · micro-VM' if node.get('runtime')=='firecracker' else 'Linux · OCI')
                if node.get('dhcp_clients') and not ips:
                    caption='DHCP'
                self.canvas.create_text(x,y+58,text=caption,fill=CANVAS['address'] if ips else CANVAS['detail'],
                                        font=(self.font,8),tags=tags+('detail',))
            else:
                title=self.canvas.create_text(x,y-54,text=name,fill=CANVAS['name'],font=(self.font,9,'bold'),tags=tags)
                subtitle=model_label(node,short=True)
                subtitle=subtitle if len(subtitle)<=30 else subtitle[:29]+'…'
                detail=self.canvas.create_text(x,y-40,text=subtitle,fill=CANVAS['detail'],font=(self.font,8),
                                               tags=tags+('detail',))
                self.title_patch(title,detail,tags)
            self.canvas.tag_bind('node:'+name,'<Button-1>',lambda event,n=name:self.node_pressed(event,n))
            self.canvas.tag_bind('node:'+name,'<Double-Button-1>',lambda event,n=name:self.device_double_click(n))
            self.canvas.tag_bind('node:'+name,'<Enter>',lambda event,n=name:self.hover_node(n,True))
            self.canvas.tag_bind('node:'+name,'<Leave>',lambda event,n=name:self.hover_node(n,False))
            # in the window's language
            shown={'running':'en marche','stopped':'arrêté','exited':'arrêté','failed':'en échec'}.get(state,state)
            self.nodes.insert('','end',iid=name,text=name,values=(node['runtime'],shown,
                                                                  '—' if memory is None else f'{memory/1048576:.1f} MiB'))
            self.library.insert('','end',iid=name,text=name)
        clouds=self.draw_exits(graph,positions,width)
        # Every device listed (up to eight rows, then the wheel): a fixed three hid the rest of a larger lab.
        self.nodes.configure(height=max(3,min(8,len(self.nodes.get_children()))))
        obstacles=[self.canvas.bbox(item) for item in self.canvas.find_all() if self.canvas.type(item)=='text']
        for node in graph['nodes']:
            x,y=positions[node['name']]
            host=node['role']=='host'
            obstacles.append((x-32 if host else x-50,y-29,x+32 if host else x+50,y+24))
        chip=CANVAS['chip'] or ('#ffffff','#e0e9f2',MUTED)
        draw_port_labels(self.canvas,port_labels,obstacles,(self.font,7),chip[2],chip[0],chip[1],scale=self.zoom)
        self.show_port_labels()
        if graph['links']:
            self.canvas.tag_lower('glow','link')  # cables run over the tiles' glow, under the tiles
        self.canvas.tag_raise('zone-label')
        self.canvas.tag_raise('port-light')  # above the devices' artwork, as a port's link light
        for index,(a,b) in enumerate(graph['links']):
            self.canvas.tag_bind('link:'+str(index),'<Button-3>',lambda event,aa=a,bb=b:self.remove_cable(aa,bb))
        running=sum(n['runtime']=='oci' and self.states.get(n['name'],{}).get('status')=='running' for n in graph['nodes'])
        stopped=bool(self.states) and all(self.states.get(n['name'],{}).get('status')=='stopped' for n in graph['nodes'])
        from .platform_support import model_mode
        self.runtime_hint.set(f'● Relevé : {running} processus OCI en marche' if running else '● Arrêt confirmé' if stopped
                              else '◇ Mode modèle : CLI, ping et simulation' if model_mode() else '○ État non observé')
        self.runtime_label.configure(fg='#159746' if running else MUTED)
        guests=sum(self.states.get(n['name'],{}).get('status')=='running' for n in graph['nodes'])
        if guests:
            self.lab_chip.configure(text=f'● Lab en marche · {guests} équipement{"s" if guests>1 else ""}',bg='#e3f6ea',fg='#157a3e')
        elif model_mode():
            self.lab_chip.configure(text='◇ Mode modèle',bg='#efe9fb',fg='#5b3aa6')
        else:
            self.lab_chip.configure(text='○ Lab arrêté · '+str(len(graph['nodes']))+' équipement'+('s' if len(graph['nodes'])>1 else ''),
                                    bg='#e8eef5',fg=MUTED)
        self.studio_lab_state(guests,len(graph['nodes']))
        self.filter_library()
        self.project_title.set(graph['name'])
        self.counts.set(f"{len(graph['nodes'])} équipements  /  {len(graph['links'])} liens  /  {graph['name']}")
        if self.zoom!=1.:
            for item in self.canvas.find_all():
                if self.canvas.type(item)=='text':
                    font=self.canvas.tk.splitlist(self.canvas.itemcget(item,'font'))
                    self.canvas.itemconfigure(item,font=(font[0],max(6,round(int(font[1])*self.zoom)),*font[2:]))
            self.canvas.scale('all',0,0,self.zoom,self.zoom)
        if self.zoom<DETAIL_ZOOM:  # a model, an address or a caption keeps its smallest font as the drawing shrinks on:
            self.canvas.itemconfigure('detail',state='hidden')  # it would run over its neighbours'; the names stay
        right=max((x for x,y in [*positions.values(),*clouds]),default=0)
        bottom=max((y for x,y in [*positions.values(),*clouds]),default=0)
        # Room on every side to centre a small lab in the view (fit_view), and to scroll a large one.
        left=min(x for x,y in [*positions.values(),*clouds]) if positions else 0
        top=min(y for x,y in [*positions.values(),*clouds]) if positions else 0
        region=(min(-100,left*self.zoom-width),min(-100,top*self.zoom-height),max(width,(right+90)*self.zoom)+width,
                max(height,(bottom+90)*self.zoom)+height)
        if tuple(float(v) for v in self.canvas.cget('scrollregion').split())!=tuple(float(v) for v in region):
            self.canvas.configure(scrollregion=region)  # only when it changes: setting it repaints the canvas and its scrollbars
        self.zoom_label.set(f'{round(self.zoom*100)} %')
        hosts=[n['name'] for n in graph['nodes'] if n['runtime']=='oci' and n['role']=='host']
        self.targets.configure(values=hosts)
        self.destination.set(destination if destination in hosts else hosts[-1] if hosts else '')
        self.show_oci_controls(bool(hosts))
        if graph['nodes']:
            chosen=previous if previous in positions else graph['nodes'][0]['name']
            self.choose_node(chosen,panel=panel or chosen!=previous)
        else:self.refresh_overview(None)

    def draw_exits(self,graph,positions,width):
        """Each port joined to this computer: a cloud beside its device, cabled to it (double-click: its settings)."""
        clouds=[]
        self.exit_points={}
        for entry in graph.get('external',[]):
            if entry['node'] not in positions:
                continue
            x,y=positions[entry['node']]
            taken=list(positions.values())+clouds
            # Where the cables run (their middles and the corners of their L), so the cloud keeps clear of them and their labels.
            cables=[]
            for a,b in graph['links']:
                if a[0] in positions and b[0] in positions:
                    (ax,ay),(bx,by)=positions[a[0]],positions[b[0]]
                    cables+=[((ax+bx)/2,(ay+by)/2),(ax,by),(bx,ay)]
            outward=1 if x<width/2 else -1
            spots=((-150*outward,0),(0,-150),(150*outward,0),(0,150),(-150*outward,-150),(150*outward,-150),(-150*outward,150),
                   (150*outward,150),(0,-260),(-260*outward,0))
            clear=lambda dx,dy,room:(all(abs(x+dx-px)+abs(y+dy-py)>140 for px,py in taken) and
                                     all(abs(x+dx-px)+abs(y+dy-py)>room for px,py in cables))
            cx,cy=next(((x+dx,y+dy) for room in (110,60,0) for dx,dy in spots if clear(dx,dy,room)),(x-150*outward,y-150))
            clouds.append((cx,cy))
            self.exit_points[entry['node'],entry['port']]=(cx,cy)
            tags=('exit','exit:'+entry['node']+':'+entry['port'])
            dx,dy=cx-x,cy-y
            start=(x+(34 if dx>0 else -34 if dx<0 else 0),y+(32 if dy>0 else -32 if dy<0 else 0))
            end=(cx-(36 if dx>0 else -36 if dx<0 else 0),cy-(26 if dy>0 else -24 if dy<0 else 0))
            self.canvas.create_line(*start,*end,fill=CANVAS['link'],width=2,dash=(6,3),tags=tags+('exit-line:'+entry['node'],))
            def cloud(target,cx,cy,tags):
                for box in ((cx-32,cy-6,cx-2,cy+18),(cx-16,cy-22,cx+16,cy+10),(cx,cy-12,cx+32,cy+16),(cx-24,cy+2,cx+24,cy+18)):
                    target.create_oval(*box,fill=TILE['face'],outline='',tags=tags)
            if not studio_art.pictures(self.canvas,lambda target:cloud(target,0,0,()),cx,cy,self.zoom,[(tags,lambda shape:True)]):
                cloud(self.canvas,cx,cy,tags)
            self.canvas.create_text(cx,cy+2,text='⇅',fill='#ffffff',font=(self.font,10,'bold'),tags=tags)
            self.canvas.create_text(cx,cy+32,text=entry['name'],fill=CANVAS['name'],font=(self.font,9,'bold'),tags=tags)
            detail='NAT · '+entry['address'].split('/')[0] if entry['mode']=='nat' else 'Pont · '+entry.get('bridge','')
            self.canvas.create_text(cx,cy+46,text=detail,fill=CANVAS['detail'],font=(self.font,8),tags=tags+('detail',))
            for sequence in ('<Double-Button-1>','<Button-3>'):
                self.canvas.tag_bind(tags[1],sequence,lambda event,n=entry['node']:self.external_dialog(n))
        return clouds

    def title_patch(self,title,detail,tags):
        """Under the studio design, a device's title sits on a patch of the canvas's colour: a cable coming from above
        goes behind the title instead of across it."""
        x1,y1,x2,y2=self.canvas.bbox(title)
        bx1,by1,bx2,by2=self.canvas.bbox(detail)
        patch=rounded_box(self.canvas,min(x1,bx1)-5,y1-1,max(x2,bx2)+5,by2+1,r=6,fill=CANVAS['background'],outline='',tags=tags,
                          scale=self.zoom)
        self.canvas.tag_lower(patch,title)

    def show_port_labels(self):
        """Ports' names: all of them while cabling or when ⚙ says always; otherwise the selected device's and those of the
        cable under the pointer, as Packet Tracer shows them on demand."""
        canvas=self.canvas
        every=getattr(self,'always_port_names',None) is not None and self.always_port_names.get() or \
            getattr(self,'tool_mode',None) is not None and self.tool_mode.get()=='cable'
        for tag in ('port-label','port-label-bg'):
            canvas.itemconfigure(tag,state='normal' if every else 'hidden')
        if every:
            return
        selected=self.nodes.selection() if hasattr(self,'nodes') else ()
        if selected:
            canvas.itemconfigure('ports-of:'+selected[0],state='normal')
        if getattr(self,'hovered_link',None) is not None:
            canvas.itemconfigure('port-names:'+str(self.hovered_link),state='normal')

    def hover_link(self,index):
        self.hovered_link=index
        self.show_port_labels()

    def link_caption(self,x,y,text,anchor,tag=None):
        """A cable's caption (its subnet, « trunk »…): plain text in the classic design, a small pill in the studio one. TAG:
        the cable's (« link:N »), so a drag can hide it."""
        tags=('link-caption','detail')+((tag,) if tag else ())
        item=self.canvas.create_text(x,y,text=text,anchor=anchor,fill=CANVAS['caption'],font=(self.font,7),tags=tags)
        if CANVAS['chip']:
            fill,border,ink=CANVAS['chip']
            x1,y1,x2,y2=self.canvas.bbox(item)
            self.canvas.itemconfigure(item,fill=ink)
            self.canvas.tag_lower(rounded_box(self.canvas,x1-7,y1-3,x2+7,y2+3,r=9,fill=fill,outline=border,tags=tags,scale=self.zoom),
                                  item)
        return item

    def choose_node(self,name,panel=True):
        """NAME selected: its outline on the canvas and, with PANEL, the device panel filled for it (once: the
        <<TreeviewSelect>> Tk sends later for this selection is skipped). Without PANEL (a drop after a drag: the panel
        already shows NAME), the outline only."""
        if not self.nodes.exists(name):
            return  # no longer in the drawing (another project was loaded meanwhile)
        self.select_events_to_skip=getattr(self,'select_events_to_skip',0)+1
        self.nodes.selection_set(name)
        self.nodes.see(name)
        if panel:
            self.select_node()
        else:
            for key in self.node_shapes:
                self.node_ring(key,key==name)
            self.show_port_labels()

    def select_node(self,event=None):
        if event is not None and getattr(self,'select_events_to_skip',0):
            self.select_events_to_skip-=1  # Tk's echo of a selection choose_node has already shown
            return
        selected=self.nodes.selection()
        node=next((n for n in self.graph['nodes'] if selected and n['name']==selected[0]),None)
        if node:
            name=node['name']
            self.selected_title.set(name)
            if self.library.selection()!=(name,):
                self.library.selection_set(name)
            for key in self.node_shapes:
                self.node_ring(key,key==name)
            self.show_port_labels()
        self.inspect_button.state(['!disabled'] if node and node['runtime']=='oci' and not self.pending else ['disabled'])
        running=node and self.states.get(node['name'],{}).get('status')=='running' and not self.pending
        # A micro-VM's terminal is its node console, in the workbench, lab stopped or running; an OCI node's is a Linux shell.
        guest=bool(node) and node['runtime']=='firecracker'
        self.console_button.state(['!disabled'] if running or (guest and not self.pending) else ['disabled'])
        self.linux_console_title.configure(text='Terminal du nœud' if guest else 'Console Linux native')
        from .ui import GUEST_CONSOLE_NOTE,OCI_CONSOLE_NOTE
        self.console_note.configure(text=GUEST_CONSOLE_NOTE if guest else OCI_CONSOLE_NOTE)
        self.console_button.configure(text=f'Ouvrir le terminal de {node["name"]}' if guest else 'Ouvrir la console Linux')
        self.catalogue_button.state(['!disabled'] if guest else ['disabled'])
        self.capture_button.state(['!disabled'] if running else ['disabled'])
        capture_ports=list(node['interfaces']) if node else []
        if node and node['runtime']=='oci':
            try:
                configured=next(n for n in self.manifest()['nodes'] if n['name']==node['name'])
            except (ValueError,KeyError,StopIteration):configured={}
            capture_ports+=list(configured.get('port_channels',{}))+list(configured.get('svis',{}))+[p for p,
                    sub in configured.get('subinterfaces',{}).items() if sub.get('vlan') is not None]
            capture_ports+=['lo']+(['br0'] if node['role']=='switch' else [])
        self.capture_ports.configure(values=list(dict.fromkeys(capture_ports)))
        if self.capture_interface.get() not in capture_ports:
            self.capture_interface.set(capture_ports[0] if capture_ports else '')

        self.verify_button.state(['!disabled'] if node and node['runtime']=='oci' and node['role']=='host' and not self.pending
                                 else ['disabled'])
        self.refresh_overview(node)
        if node:
            self.load_config()
        self.config_apply.state(['!disabled'] if node and not self.pending and self.config_baseline is not None else ['disabled'])

    def set_zoom(self,value,x=None,y=None):
        value=max(.45,min(1.75,value))
        if abs(value-self.zoom)<.001:
            return
        x=self.canvas.winfo_width()/2 if x is None else x
        y=self.canvas.winfo_height()/2 if y is None else y
        logical_x=self.canvas.canvasx(x)/self.zoom
        logical_y=self.canvas.canvasy(y)/self.zoom
        self.dragging=None
        self.panning=False
        self.zoom=value
        self.draw(self.graph,self.states)
        self.view_origin(logical_x*self.zoom-x,logical_y*self.zoom-y)

    def wheel_zoom(self,event,direction=None):
        direction=direction if direction is not None else (1 if event.delta>0 else -1)
        self.set_zoom(self.zoom*(1.12 if direction>0 else 1/1.12),event.x,event.y)
        return 'break'

    def reset_view(self):
        self.dragging=None
        self.panning=False
        self.zoom=1.
        self.view_moved=False
        self.draw(self.graph,self.states)
        self.fit_view()

    def fit_view(self):
        """Zoom out (never below 45 %: smaller, the names are unreadable) until every device shows, then centre the drawing
        in the canvas."""
        bounds=layout_bounds(self.graph,getattr(self,'drawn_positions',{})) if getattr(self,'graph',None) else None
        self.canvas.update_idletasks()
        width,height=max(300,self.canvas.winfo_width()-16),max(200,self.canvas.winfo_height()-16)
        if bounds is None:
            return self.view_origin(0,0)
        x1,y1,x2,y2=bounds

        def zoom_for(w,h):
            return max(.45,min(1.,w/max(1,x2-x1),h/max(1,y2-y1)))
        # The « what next » card sits at the bottom right. A lab that would reach under it goes above it or beside it,
        # whichever leaves it larger; one that ends before it keeps the whole canvas.
        guide=getattr(self,'guide',None)
        corner=guide.corner(self.canvas) if guide is not None else None
        area=(width,height)

        def clear(w,h):  # centred in W x H, the lab ends left of the card or above it
            z=zoom_for(w,h)
            return (x2-x1)*z/2+w/2+8<=corner[0]-4 or (y2-y1)*z/2+h/2+8<=corner[1]-4
        if corner is not None and not clear(width,height):
            beside,above=(corner[0]-12,height),(width,corner[1]-12)
            area=beside if zoom_for(*beside)>zoom_for(*above) else above
        wanted=zoom_for(*area)
        if abs(wanted-self.zoom)>.001:
            self.zoom=wanted
            self.draw(self.graph,self.states)
        z=self.zoom
        self.view_origin(((x1+x2)/2)*z-area[0]/2-8,((y1+y2)/2)*z-area[1]/2-8)
        self.zoom_label.set(f'{round(self.zoom*100)} %')

    def view_origin(self,x,y):
        region=tuple(float(v) for v in self.canvas.cget('scrollregion').split())
        self.canvas.xview_moveto((x-region[0])/max(1,region[2]-region[0]))
        self.canvas.yview_moveto((y-region[1])/max(1,region[3]-region[1]))

    def begin_pan(self,event):
        self.view_moved=True
        self.dragging=None
        self.panning=True
        self.canvas.focus_set()
        self.canvas.configure(cursor='fleur')
        self.canvas.scan_mark(event.x,event.y)
        return 'break'

    def pan_motion(self,event):
        if self.panning:
            self.canvas.scan_dragto(event.x,event.y,gain=1)
        return 'break'

    def end_pan(self,event=None):
        self.panning=False
        self.canvas.configure(cursor='crosshair' if self.edit_mode=='cable' else '')
        return 'break'

    def node_ring(self,name,shown):
        """NAME's outline, while it is selected or under the pointer: a smooth ring on its selection box (« ring:NAME »).
        It moves with the device and lets the pointer through to what lies under it."""
        self.canvas.delete('ring:'+name)
        shape=self.node_shapes.get(name)
        if not shown or shape is None:
            return
        points=self.canvas.coords(shape)
        ring=rounded_box(self.canvas,min(points[0::2]),min(points[1::2]),max(points[0::2]),max(points[1::2]),r=16*self.zoom,
                         fill='',outline=CANVAS['selection'],width=2,tags=('node:'+name,'ring:'+name))
        self.canvas.itemconfigure(ring,state='disabled')
        self.canvas.tag_raise(ring,shape)

    def dot(self,x,y,radius,fill,outline,tags):
        """A round light on the drawing (a port's state, a cable's end), smooth."""
        def light(target,x,y,tags):
            target.create_oval(x-radius,y-radius,x+radius,y+radius,fill=fill,outline=outline,tags=tags)
        if not studio_art.pictures(self.canvas,lambda target:light(target,0,0,()),x,y,self.zoom,[(tags,lambda shape:True)]):
            light(self.canvas,x,y,tags)

    def hover_node(self,name,active):
        if name not in self.node_shapes:
            return
        selected=self.nodes.selection()
        self.node_ring(name,active or name in selected)
        for index,link in enumerate(self.graph['links']):
            if any(end[0]==name for end in link) and index in self.link_shapes:
                width=2.8 if active else 2
                self.canvas.itemconfigure(self.link_shapes[index],fill=CANVAS['link_hover'] if active else CANVAS['link'],width=width)
        if not self.panning:
            self.canvas.configure(cursor='crosshair' if self.edit_mode=='cable' else 'hand2' if active else '')
