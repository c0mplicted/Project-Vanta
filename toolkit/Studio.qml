import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects

ApplicationWindow {
    id: win
    width: 1460
    height: 940
    minimumWidth: 880
    minimumHeight: 620
    visible: false
    title: "VANTA · ECLIPSE Engine"
    color: "#050609"
    property var s: vanta.state
    property int page: 0
    property var clips: []
    property string clipSignature: ""
    property string previousStatus: ""
    readonly property color muted: "#a4b6d3"
    readonly property color line: "#344052"
    readonly property bool hasClip: s.selected >= 0
    readonly property var source: s.clip.source || ({})
    onClosing: function(event) {
        if (s.busy) { event.accepted = false; closeDialog.open() }
    }
    Component.onCompleted: vanta.initialize()
    Connections {
        target: vanta
        function onPatchRequested(count) { patchDialog.count=count; patchDialog.open() }
        function onChanged() {
            let signature = JSON.stringify(win.s.files)
            if (signature !== win.clipSignature) {
                win.clipSignature = signature
                win.clips = win.s.files
            }
            
            if(win.s.status === "Export complete" && win.previousStatus !== "Export complete") {if(!win.pref.reduced)completePulse.restart();prefs.announce()}
            win.previousStatus = win.s.status
        }
    }

    component Copy: Text {
        color: "#edf1fa"
        font.family: "Segoe UI"
        font.pixelSize: 15 * win.fs
        renderType: Text.QtRendering
        elide: Text.ElideRight
    }
    component SpringButton: AbstractButton {
        id: button
        property bool primary: false
        property bool quiet: false
        property int size: 15
        implicitWidth: Math.max(88, label.implicitWidth + 38)
        implicitHeight: 44
        hoverEnabled: true
        scale: win.pref.reduced ? 1 : down ? .96 : hovered && enabled ? 1.018 : 1
        Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
        background: Rectangle {
            radius: height / 2
            color: !button.enabled ? (button.quiet?"transparent":"#222938") : button.primary ? (button.hovered ? "#edf1fa" : win.accent) : button.hovered ? "#354256" : button.quiet ? "transparent" : "#b3242d3d"
            border.width: button.visualFocus ? 2 : button.primary || button.quiet ? 0 : 1
            border.color:button.visualFocus?"#edf1fa":"#3e4c62"
            Behavior on color { ColorAnimation { duration: win.ms(140) } }
        }
        contentItem: Copy {
            id: label
            text: button.text
            color: !button.enabled ? "#93a1ba" : button.primary ? "#0c0d10" : "#ededf1"
            font.pixelSize: button.size*win.fs
            font.weight: Font.DemiBold
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }
    component Pick: ComboBox {
        id: pick
        implicitHeight: 43
        implicitWidth: 130
        font.family: "Segoe UI"
        font.pixelSize: 14
        textRole: "label"
        valueRole: "value"
        contentItem: Copy {
            text: pick.displayText
            color: pick.enabled ? "#eaeaf0" : "#70727d"
            leftPadding: 14
            rightPadding: 24
            verticalAlignment: Text.AlignVCenter
        }
        indicator: VantaGlyph { x: parent.width-29; y:14; width:15;glyph:"down";rotation:pick.popup.visible?180:0; Behavior on rotation {NumberAnimation {duration: win.ms(160);easing.type:Easing.OutCubic}} }
        background: Rectangle { color: "#111216"; radius: 13; border.color: pick.activeFocus ? "#b1b2bf" : win.line }
        delegate: ItemDelegate {
            required property var modelData
            required property int index
            width: pick.width
            height: 40
            enabled: modelData.allowed !== false
            contentItem: Copy { text: modelData.label; color: parent.enabled ? "#f4f4f6" : "#5f606a"; verticalAlignment: Text.AlignVCenter }
            background: Rectangle { radius: 9; color: parent.highlighted ? "#2f3038" : "transparent" }
            highlighted: pick.highlightedIndex === index
        }
        popup: Popup {
            margins:10
            y: pick.height + 6
            width: pick.width
            padding: 7
            implicitHeight: contentItem.implicitHeight + 14
            background: Surface { color:"#ee101218"; radius:16;border.color:"#41506a" }
            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: pick.popup.visible ? pick.delegateModel : null
                currentIndex: pick.highlightedIndex
            }
            enter: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: win.ms(130) }
                    NumberAnimation { property: "scale"; from: 0.92; to: 1; duration: win.ms(270); easing.type: Easing.OutBack; easing.overshoot: 1.3 }
                }
            }
            exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: win.ms(90) } }
        }
    }
    component Field: TextField {
        color: "#eeeeef"
        font.family: "Segoe UI"
        font.pixelSize: 15
        implicitHeight: 45
        selectByMouse: true
        selectionColor: "#595d6b"
        placeholderTextColor: "#797c89"
        background: Rectangle { color: "#121317"; radius: 13; border.color: parent.activeFocus ? "#aaaebb" : win.line }
        leftPadding: 14
    }
    component Toggle: AbstractButton {
        id: toggle
        checkable: true
        implicitWidth: 48
        implicitHeight: 28
        background: Rectangle {
            radius: 14
            border.color:toggle.visualFocus?"white":"transparent"; color: toggle.checked ? win.accent : "#36373d"
            Behavior on color { ColorAnimation { duration: win.ms(170) } }
            Rectangle {
                width: 20; height: 20; radius: 10; y: 4
                x: toggle.checked ? 24 : 4
                color: "#0b0c0f"
                scale: toggle.down ? 0.86 : 1
                Behavior on x { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
            }
        }
    }
    component Modal: Dialog {
        anchors.centerIn: parent
        modal: true
        padding: 26
        width: Math.min(win.width - 80, 690)
        background: Surface { color: "#fa101218"; border.color: "#465169"; radius: 24 }
        enter: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: win.ms(150) }
                NumberAnimation { property: "scale"; from: .92; to: 1; duration: win.ms(380); easing.type: Easing.OutBack; easing.overshoot: 1.2 }
            }
        }
        exit: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; to: 0; duration: win.ms(130) }
                NumberAnimation { property: "scale"; to: .96; duration: win.ms(150); easing.type: Easing.InCubic }
            }
        }
        Overlay.modal: Rectangle { color: "#b2050609"; Behavior on opacity { NumberAnimation { duration: win.ms(160) } } }
    }

    property var pref: prefs.values
    readonly property real zoom: pref.scale/100
    readonly property real fs: pref.fontSize/100
    readonly property real gap: [12,18,24][pref.density]
    readonly property color accent: ["#c0d6fb","#c9bef9","#93dccc","#efcda8","#edf1fa"][pref.accent]
    readonly property real fx: pref.effects/100
    readonly property bool software: GraphicsInfo.api === GraphicsInfo.Software
    readonly property bool lite: pref.saver || pref.quality===1 || software
    readonly property bool moving: !s.busy && !pref.reduced && !lite && pref.ambient && pref.background!==3 && pref.brightness>0 && win.visible && win.visibility!==Window.Minimized && (win.active || !pref.pause)
    property real clockTime: 0
    // A single launch-only timeline. Navigation owns flight independently.
    property real revealTime: 0
    function easeWindow(lo,hi) {
        let x=Math.max(0,Math.min(1,(revealTime-lo)/(hi-lo)))
        return x*x*(3-2*x)
    }
    readonly property real settle: pref.reduced ? 1 : easeWindow(.06,.74)
    readonly property real brand: easeWindow(.28,.7)
    readonly property real caption: easeWindow(.4,.76)
    readonly property real callout: easeWindow(.51,.8)
    readonly property real pop: {
        if(pref.reduced || revealTime>=1)return 1
        let u=Math.max(0,(revealTime-.51)/.49)
        return 1-.076*Math.exp(-7*u)*(Math.cos(8*u)+.875*Math.sin(8*u))
    }
    NumberAnimation {
        id:entrance; target:win;property:"revealTime";from:0;to:1
        duration:win.pref.reduced ? 175 : win.ms(1460)
        paused:win.visibility===Window.Minimized
    }

    // The entrance is launch-only. The scene survives both navigation directions.
    onVisibleChanged: if(visible && revealTime===0 && !entrance.running)entrance.start()
    property real flight: 0
    property bool entering: false
    property bool entered: false
    
    property bool simpleLaunch:false
    readonly property real approach:simpleLaunch ? (flight<.42?0:1) : flight
    function ms(v) { return pref.reduced ? 0 : Math.round(v*100/pref.speed) }
    function ramp(a,b){let u=Math.min(1,Math.max(0,(flight-a)/(b-a)));return u*u*(3-2*u)}
    function home(){
        if(!entered || entering)return
        simpleLaunch=pref.reduced || software || !pref.intensity
        entering=true
        entered=false
        retreat.start()
    }
    NumberAnimation {
        id:retreat;target:win;property:"flight";from:1;to:0
        duration:win.simpleLaunch?200:win.ms(1520)
        easing.type:Easing.BezierSpline;easing.bezierCurve:[.82,0,.58,1,1,1]
        onFinished:{win.entering=false;ignition.forceActiveFocus()}
    }
    function start() {
        if(entering || entered)return
        simpleLaunch=pref.reduced || software || !pref.intensity
        entering=true
        travel.start()
    }
    NumberAnimation {
        id: travel; target: win; property:"flight"; from:0; to:1
        duration: (pref.reduced || software || !pref.intensity) ? 200 : win.ms(1520)
        easing.type:Easing.BezierSpline; easing.bezierCurve:[.42,0,.18,1,1,1]
        onFinished: { win.entered=true; win.entering=false; workspace.forceActiveFocus() }
    }
    // Integrate actual elapsed time, never a nominal timer interval.
    Timer {
        id:orbitTick
        property double last:0
        running:win.moving
        onRunningChanged:last=Date.now()
        interval:[win.entered && win.pref.quality!==3 ? 33 : 16,66,33,16][win.pref.rate]; repeat:true
        onTriggered:{
            let now=Date.now()
            if(last>0 && now>=last && now-last<2000)win.clockTime+=(now-last)*.001
            last=now
        }
    }
    HoverHandler { id: pointer; enabled:win.moving && win.pref.parallax>0 }
    Image { id: field; source:"surface.png"; visible:false; mipmap:true }
    ShaderEffect {
        id: world; anchors.fill:parent
        visible:!win.software
        property var terrain: field
        property vector2d viewport:Qt.vector2d(width,height)
        property real dx: pointer.hovered ? (pointer.point.position.x/width-.5)*win.pref.parallax*.00039 : 0
        property real dy: pointer.hovered ? (pointer.point.position.y/height-.5)*win.pref.parallax*.00031 : 0
        Behavior on dx { NumberAnimation {duration:win.ms(270);easing.type:Easing.OutCubic} }
        Behavior on dy { NumberAnimation {duration:win.ms(270);easing.type:Easing.OutCubic} }
        property vector2d drift:Qt.vector2d(dx,dy)
        property real clockTime:win.clockTime
        property real spin: (win.clockTime%480)*Math.PI/240
        property real arrival:win.settle
        property real flight:win.approach
        property real intensity:win.pref.intensity*.01
        property real stars:win.pref.stars*.01
        property real glow:Math.max(.28*(1-win.flight),win.pref.glow*.01)
        property real light:Math.max(.48*(1-win.flight),win.pref.brightness*.01)
        property real dust:win.pref.particles && !win.lite ? win.fx : 0
        property real palette:win.pref.background
        property real detail:win.lite ? 0 : 1
        fragmentShader:"orbit.qsb"
    }
    ShaderEffectSource {
        id: sky
        sourceItem:win.software ? null : world
        anchors.fill:parent; hideSource:true
        visible:!win.software && (win.pref.background!==3 || !win.entered)
        opacity:win.easeWindow(0,.49)*(win.pref.background===3 ? 1-win.ramp(.48,1) : 1)*(win.simpleLaunch?Math.min(1,Math.abs(win.flight-.42)*3):1)
        property real factor: (win.lite ? .55 : win.pref.quality===3 ? 1 : win.pref.quality===2 ? .78 : Math.min(1,1520/width))*win.pref.resolution*.01
        textureSize:Qt.size(Math.max(64,width*factor),Math.max(64,height*factor))
        smooth:true
    }
    Image {
        anchors.fill:parent; visible:win.software; fillMode:Image.PreserveAspectCrop
        source:win.software ? "fallback.jpg" : ""
        opacity:win.easeWindow(0,.49)*(1-win.flight)*Math.max(.48,win.pref.brightness*.01)
    }
    component VantaGlyph: Image {
        property string glyph
        width:20;height:width;sourceSize:Qt.size(width*2,height*2);smooth:true
        source:glyph ? "art/"+glyph+".svg" : ""
    }
    component Surface: Rectangle {
        id: glass
        radius:22; color:win.lite || win.pref.background===3 ? "#e8101218" : "transparent"
        border.color:win.lite || win.pref.background===3 ? win.line : "transparent"
        ShaderEffect {
            anchors.fill:parent; visible:!win.lite && win.pref.background!==3
            property var backdrop:sky
            property vector2d extent:Qt.vector2d(width,height)
            property vector4d region: {
                let update=pages.slide+scroll.contentX+scroll.contentY+win.flight+win.zoom+win.gap+glass.x+glass.y
                let pos=glass.mapToItem(sky,0,0,width,height)
                return Qt.vector4d(pos.x/sky.width,pos.y/sky.height,pos.width/sky.width,pos.height/sky.height)
            }
            property real curve:glass.radius
            property real tint:win.pref.opacity*.01
            property real diffusion:win.pref.blur*.01
            property real fx:win.fx
            fragmentShader:"frost.qsb"
        }
    }
    Item {
        id: launch; anchors.fill:parent; visible:!win.entered
        opacity:1-win.ramp(0,.27)
        Column {
            width:parent.width; y:parent.height*.656-(win.simpleLaunch?0:win.approach*130); spacing:Math.min(18,win.height*.016)
            Image {
                anchors.horizontalCenter:parent.horizontalCenter; width:Math.min(win.width*.38,win.height*.388);height:width*36/245
                source:"art/wordmark.svg"; sourceSize.width:900; smooth:true
                opacity:win.brand
                transform:Translate { y:win.pref.reduced?0:(1-win.brand)*12 }
                layer.enabled:!win.lite && !win.pref.reduced && win.fx>0 && win.brand<1
                layer.effect:MultiEffect {blurEnabled:true;blurMax:8;blur:(1-win.brand)*win.fx*.6}

            }
            Copy {
                anchors.horizontalCenter:parent.horizontalCenter
                opacity:win.caption
                transform:Translate {y:win.pref.reduced?0:(1-win.caption)*8}
                text:"Video mastering  /  ECLIPSE Engine"; font.pixelSize:16*win.fs; font.letterSpacing:.6; color:win.muted
            }
            Item { width:1;height:win.height*.006 }
            SpringButton {
                id: ignition; objectName:"getStarted"; focus:true
                opacity:win.callout
                transform:[
                    Translate { y:win.pref.reduced?0:10*(1-win.callout) },
                    Scale { origin.x:ignition.width/2;origin.y:ignition.height/2;xScale:win.pop;yScale:win.pop }
                ]
                anchors.horizontalCenter:parent.horizontalCenter
                text:"Get Started"; implicitWidth:208; implicitHeight:54; primary:true; size:17
                onClicked:win.start()
                Keys.onReturnPressed:win.start()
                Keys.onEnterPressed:win.start()
            }
        }
        Copy { anchors.bottom:parent.bottom;anchors.bottomMargin:19;anchors.horizontalCenter:parent.horizontalCenter
            opacity:win.caption;text:"VANTA   /   "+prefs.version; color:"#8593ac";font.pixelSize:11; font.letterSpacing:2 }
    }
    Flickable {
        id:scroll;objectName:"workspaceScroll";anchors.fill:parent;clip:true
        opacity: win.ramp(.45,.92)
        enabled:win.entered
        contentWidth:workspace.width*win.zoom;contentHeight:workspace.height*win.zoom
        boundsBehavior:Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        ScrollBar.horizontal: ScrollBar {}
        Item {
            id:workspace
            width:Math.max(970,scroll.width/win.zoom)
            height:Math.max(704,scroll.height/win.zoom)
            scale:win.zoom;transformOrigin:Item.TopLeft
            readonly property real margin:Math.min(66,width*.038)
            readonly property real reveal:win.ramp(.51,.96)
            Item {
                id:nav
                x:parent.margin; width:parent.width-x*2; height:58
                y:win.gap+6-(win.simpleLaunch?0:1-workspace.reveal)*30
                SpringButton {
                    id:back;objectName:"returnHome";text:"Home";implicitWidth:42;implicitHeight:42
                    anchors.verticalCenter:parent.verticalCenter
                    background:Surface {radius:21; border.color:back.hovered?win.accent:win.line
                        Rectangle {anchors.fill:parent;radius:21;color:back.hovered?"#24aecfff":"transparent";Behavior on color{ColorAnimation{duration:win.ms(160)}}}}
                    contentItem:Item {VantaGlyph{glyph:"back";anchors.centerIn:parent;width:19}}
                    ToolTip.visible:hovered;ToolTip.text:"Return to welcome";ToolTip.delay:420
                    onClicked:win.home()
                }
                Image { x:56;width:142;height:22;sourceSize.width:420;source:"art/wordmark.svg";anchors.verticalCenter:parent.verticalCenter }
                Surface {
                    anchors.centerIn:parent; width:438;height:54;radius:27
                    Rectangle {
                        x:6+win.page*142;y:6;width:142;height:42;radius:21;color:win.accent
                        Behavior on x { NumberAnimation {duration:win.ms(325);easing.type:Easing.OutBack;easing.overshoot:.58} }
                    }
                    Repeater {
                        model:["Optimize","Exports","Check video"]
                        delegate: AbstractButton {
                            required property int index
                            required property string modelData
                            objectName:"nav"+index
                            text:modelData;x:6+index*142;y:6;width:142;height:42;hoverEnabled:true
                            onClicked:win.page=index
                            background:Rectangle {radius:21;color:parent.hovered||parent.visualFocus?"#18ffffff":"transparent";Behavior on color { ColorAnimation {duration:win.ms(130)} } }
                            contentItem:Copy { text:modelData;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter
                                color:index===win.page?"#09111e":"#e0e7f6"; font.weight:Font.DemiBold
                                Behavior on color {ColorAnimation {duration:win.ms(180)}} }
                        }
                    }
                }
                SpringButton { objectName:"preferences"; anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter
                    text:"Settings";implicitWidth:48;implicitHeight:48
                    contentItem:Item {VantaGlyph { glyph:"settings";anchors.centerIn:parent;width:23 }}
                    onClicked:settings.open()
                    ToolTip.visible:hovered;ToolTip.text:"Preferences    Ctrl+,";ToolTip.delay:450
                }
            }
            Column {
                x:parent.margin+4;y:nav.y+nav.height+win.gap+4;spacing:3;opacity:workspace.reveal
                Copy { text:["Video optimizer","Exports","Check video"][win.page];font.pixelSize:Math.min(42,workspace.height*.044)*win.fs;font.weight:Font.DemiBold;font.letterSpacing:-.9 }
                Copy { visible:workspace.height>=815 || (win.pref.density<2 && win.fs<=1 && workspace.height>738); text:["Prepare your clips for upload.","Finished files from this session.","Missing stats? Check temporarily downloads the best available stream to measure it."][win.page];font.pixelSize:16*win.fs;color:"#c5d2e7" }
            }


    Item {
        id: pages
        x: workspace.margin; y: Math.min(224,workspace.height*.209+win.gap+9)
        width: parent.width - x*2; height: parent.height-y-win.gap-8
        opacity:workspace.reveal
        transform: Translate {y:(win.simpleLaunch?0:1-workspace.reveal)*48*win.pref.intensity*.01}
        clip: true
        property real slide: win.page
        Behavior on slide { NumberAnimation {duration: win.ms(365);easing.type:Easing.InOutCubic} }

        Item {
            id: optimize
            x: -pages.slide * pages.width
            width: pages.width; height: pages.height
            enabled: win.page === 0
            readonly property real rightWidth: Math.max(374, Math.min(505,width * .35))
            Surface {
                id: sourceCard
                width: parent.width - parent.rightWidth - win.gap
                height: parent.height - queueCard.height - win.gap
                Copy { x: 30; y: 22; text: "Source video"; font.pixelSize: 20*win.fs; font.weight: Font.DemiBold }
                SpringButton { anchors.right: parent.right; anchors.rightMargin: 20; y: 18; text: "Inspect"; visible: win.hasClip; quiet: true; onClicked: { vanta.inspect_clip(); logs.open() } }
                Rectangle {
                    id: drop
                    anchors { left: parent.left; right: parent.right; top: parent.top; bottom: localFooter.top; margins: 18; topMargin: 68; bottomMargin: 10 }
                    color: dropArea.containsDrag ? "#70233858" : "#30050810"
                    radius: 16
                    border.width: dropArea.containsDrag ? 2 : 1
                    border.color:dropArea.containsDrag ? win.accent : "#203f587e"
                    scale: dropArea.containsDrag ? .97 : 1
                    Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                    Behavior on color { ColorAnimation { duration: win.ms(180) } }
                    Image {
                        anchors.fill: parent; anchors.margins: 15
                        source: win.s.clip.image || ""
                        fillMode: Image.PreserveAspectFit
                        opacity: status === Image.Ready ? .48 : 0
                        asynchronous: true
                        Behavior on opacity { NumberAnimation { duration: win.ms(280); easing.type: Easing.OutCubic } }
                    }
                    Rectangle { anchors.fill: parent; radius: 24; color: "#50000000"; visible: win.hasClip }
                    Column {
                        anchors.centerIn: parent
                        width: parent.width - 42
                        spacing: Math.max(5,Math.min(15,drop.height*.032))
                        scale:Math.min(1,(drop.height-12)/Math.max(1,implicitHeight))
                        Rectangle {
                            id: completionMark
                            width: 84; height: 84; radius: 42; anchors.horizontalCenter: parent.horizontalCenter
                            color:"#80304766";border.color:"#628ca8d3"
                            Rectangle { anchors.fill:parent;anchors.margins:-7;radius:height/2;color:"transparent";border.color:"#253d689e" }
                            scale: dropArea.containsDrag ? 1.17 : 1
                            Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                            VantaGlyph {
                                anchors.centerIn:parent;width:36
                                visible:!win.s.busy
                                glyph:win.s.status==="Export complete"?"check":"upload"
                            }
                            VantaGlyph {
                                anchors.centerIn:parent;width:36
                                glyph:"loading"; visible:win.s.busy
                                rotation:0
                                RotationAnimation on rotation {from:0;to:360;duration:1200;loops:Animation.Infinite;running:win.s.busy&&!win.pref.reduced}
                            }
                        }
                        Copy {
                            width: parent.width; horizontalAlignment: Text.AlignHCenter
                            text: win.s.busy ? win.s.status : dropArea.containsDrag ? "Release to import" : win.hasClip ? win.s.clip.name : "Drop your video here"
                            font.pixelSize: (win.hasClip ? 24 : 31)*win.fs; font.weight: Font.DemiBold
                        }
                        Copy { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: win.hasClip ? win.s.clip.details : "MP4 · MOV · MKV"; color: "#b0b2bd"; font.pixelSize: 17 }
                        SpringButton { anchors.horizontalCenter: parent.horizontalCenter; text: win.hasClip ? "Add videos" : "Choose video"; primary: true; implicitWidth: 188; implicitHeight: 49; size: 16; enabled: !win.s.busy; onClicked: vanta.browse() }
                    }
                    DropArea {
                        id: dropArea
                        anchors.fill: parent
                        enabled: !win.s.busy
                        onDropped: function(dropEvent) {
                            if(dropEvent.hasUrls) { vanta.drop(dropEvent.urls); dropEvent.acceptProposedAction() }
                        }
                    }
                }
                Item {
                    id: localFooter
                    height: 52; anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 24; bottomMargin: 0 }
                    Rectangle { width: parent.width; height: 1; color: "#292a30" }
                    Row {anchors.centerIn:parent;spacing:8;VantaGlyph {glyph:"lock";width:15;opacity:.78;y:2} Copy {text:"Processed locally on your device";color:win.muted;font.pixelSize:14*win.fs}}
                }
            }
            Surface {
                id: queueCard
                width: sourceCard.width; height: win.clips.length ? 133 : 76
                anchors.bottom: parent.bottom
                Behavior on height { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                Copy { x: 26; y: 22; text: "Queue" + (win.clips.length ? "  ·  " + win.clips.length : ""); font.pixelSize: 20; font.weight: Font.DemiBold }
                Copy { x: 142; y: 28; text: "Your clips will appear here"; visible: !win.clips.length; color: win.muted }
                SpringButton { anchors.right: parent.right; anchors.rightMargin: 14; y: 10; text: "Clear"; quiet: true; visible: win.clips.length > 0; enabled: !win.s.busy; onClicked: vanta.clear() }
                ListView {
                    x: 15; y: 58; width: parent.width - 30; height: parent.height - 67
                    clip: true; spacing: 4
                    model: win.clips
                    ScrollBar.vertical: ScrollBar {}
                    populate: Transition { NumberAnimation {properties:"opacity";from:0;to:1;duration:win.ms(190)} NumberAnimation {properties:"x";from:15;to:0;duration:win.ms(280);easing.type:Easing.OutCubic} }
                    add: Transition { NumberAnimation { properties: "opacity"; from: 0; to: 1; duration: win.ms(180) } NumberAnimation { properties: "x"; from: 35; to: 0; duration: win.ms(340); easing.type: Easing.OutBack } }
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: ListView.view.width - 8; height: 56; radius: 13
                        color: index === win.s.selected ? "#282a32" : "#141519"
                        Behavior on color { ColorAnimation { duration: win.ms(150) } }
                        MouseArea { anchors.fill: parent; onClicked: vanta.select(index) }
                        Image { x: 8; y: 6; width: 58; height: 44; source: modelData.image; fillMode: Image.PreserveAspectCrop; asynchronous: true }
                        Column { x: 78; y: 7; width: parent.width - 130; spacing: 3
                            Copy { width: parent.width; text: modelData.name; font.pixelSize: 14; font.weight: Font.DemiBold }
                            Copy { width: parent.width; text: modelData.details; color: win.muted; font.pixelSize: 12 }
                        }
                        SpringButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 40; text: "×"; quiet: true; enabled: !win.s.busy; onClicked: vanta.remove(index) }
                    }
                }
            }
            Surface {
                id: engineCard
                property bool ai: false
                opacity:win.ramp(.64,1); transform:Translate {x:(win.simpleLaunch?0:1-win.ramp(.6,1))*42*win.pref.intensity*.01}
                anchors.right: parent.right
                width: parent.rightWidth; height: parent.height
                Row {
                    x:22;y:22;spacing:10
                    VantaGlyph {glyph:"eclipse";width:32}
                    SpringButton { text:"ECLIPSE Engine";implicitWidth:145;implicitHeight:36;primary:!engineCard.ai;quiet:!primary;enabled:!win.s.busy;onClicked:engineCard.ai=false }
                    SpringButton { text:"AI Upscale";implicitWidth:115;implicitHeight:36;primary:engineCard.ai;quiet:!primary;enabled:!win.s.busy;onClicked:engineCard.ai=true }
                }
                Rectangle {
                    x:27;y:66;width:7;height:7;radius:4;color:win.s.phase==="Error"?"#ffa3a3":win.s.phase==="Completed"?"#94dec8":win.accent
                }
                Copy {x:46;y:59;text:win.s.phase;color:win.muted;font.pixelSize:14}
                Flickable {
                    id: engineScroll;objectName:"engineScroll"
                    visible:!engineCard.ai
                    x: 22; y: 93; width: parent.width - 44
                    height: parent.height - y - actionBox.height - 29
                    contentHeight: settingsContent.height+4
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    Column {
                        id: settingsContent
                        width: engineScroll.width; spacing: 9
                        Item {
                            width: parent.width; height: 202
                            readonly property int selectedMode: win.s.mode === "preserve" ? 0 : win.s.mode === "smooth" ? 1 : 2
                            Rectangle {
                                x: 0; y: parent.selectedMode * 70; width: parent.width; height: 62
                                radius: 15; color:Qt.tint("#192333",Qt.rgba(win.accent.r,win.accent.g,win.accent.b,.17));border.color:win.accent
                                Behavior on y { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                            }
                            Repeater {
                                model: [
                                    {key:"preserve",title:"Preserve Quality",desc:"Keep original detail"},
                                    {key:"smooth",title:"Smooth Mobile",desc:"Adaptive quality · H.264"},
                                    {key:"standard",title:"Standard",desc:"Control your export settings"}
                                ]
                                delegate: AbstractButton {
                                    required property var modelData
                                    required property int index
                                    objectName:modelData.key; text: modelData.title
                                    y: index * 70; width: parent.width; height: 62
                                    enabled: !win.s.busy
                                    property bool selected: win.s.mode === modelData.key
                                    scale: down ? .965 : 1
                                    Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                                    background: Rectangle { radius: 15; color: parent.hovered?"#13ffffff":"transparent";border.color:parent.visualFocus?win.accent:"transparent";Behavior on color {ColorAnimation {duration: win.ms(130)}} }
                                    onClicked: vanta.option("mode",modelData.key)
                                    Rectangle { x: 21; anchors.verticalCenter: parent.verticalCenter; width: 21; height: 21; radius: 11; color: "transparent"; border.width: 1.5; border.color: parent.selected ? win.accent : "#a2a5ae"
                                        Rectangle { anchors.centerIn: parent; width: 11; height: 11; radius: 6; color: win.accent; scale: parent.parent.selected ? 1 : 0; Behavior on scale { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} } }
                                    }
                                    Column { x: 58; anchors.verticalCenter: parent.verticalCenter; spacing: 3
                                        Copy { text: modelData.title; color: parent.parent.selected ? "#edf1fa" : "#cbd5e8"; font.pixelSize: 17*win.fs; font.weight: Font.DemiBold; Behavior on color { ColorAnimation { duration: win.ms(140) } } }
                                        Copy { text: modelData.desc; color: parent.parent.selected ? "#cfdaee" : win.muted; font.pixelSize: 13*win.fs; Behavior on color { ColorAnimation { duration: win.ms(140) } } }
                                    }
                                }
                            }
                        }
                        Item {
                            width:parent.width;height:win.s.mode==="preserve"?82:0;clip:true
                            enabled:win.s.mode==="preserve"&&!win.s.busy
                            Behavior on height {NumberAnimation {duration:win.ms(240);easing.type:Easing.OutCubic}}
                            Column {width:parent.width-63;spacing:3;y:4
                                Copy {text:"HandBrake preprocessing";font.weight:Font.DemiBold}
                                Copy {width:parent.width;wrapMode:Text.Wrap;font.pixelSize:13;color:win.muted
                                    text:win.s.cli?"Convert eligible SDR clips to H.264 only when needed.":"Locate HandBrakeCLI in Export settings."}
                            }
                            Toggle {objectName:"preserveHB";Accessible.name:"HandBrake preprocessing";anchors.right:parent.right;y:16
                                checked:win.s.options.preserve_hb;onClicked:vanta.option("preserve_hb",checked)}
                        }
                        Item {
                            width:parent.width;height:win.s.mode==="smooth"?160:0;clip:true
                            enabled:win.s.mode==="smooth"&&!win.s.busy
                            Behavior on height {NumberAnimation {duration:win.ms(240);easing.type:Easing.OutCubic}}
                            Column {width:parent.width-63;spacing:3;y:4
                                Copy {text:"Adaptive timing";font.weight:Font.DemiBold}
                                Copy {width:parent.width;wrapMode:Text.Wrap;font.pixelSize:13;color:win.muted
                                    text:"Check frame timing with FFmpeg. Keep variable timing."}
                            }
                            Toggle {objectName:"adaptive";Accessible.name:"Adaptive timing";anchors.right:parent.right;y:16
                                checked:win.s.options.adaptive;onClicked:vanta.option("adaptive",checked)}
                            Column {width:parent.width-63;spacing:3;y:86
                                Copy {text:"HandBrake preprocessing";font.weight:Font.DemiBold}
                                Copy {width:parent.width;wrapMode:Text.Wrap;font.pixelSize:13;color:win.muted
                                    text:"Try a smaller high-quality H.264 encode. Uses FFmpeg for trims and resizing."}
                            }
                            Toggle {objectName:"smoothHB";Accessible.name:"Smooth HandBrake compression";anchors.right:parent.right;y:100
                                checked:win.s.options.smooth_hb;onClicked:vanta.option("smooth_hb",checked)}
                        }
                        Rectangle { width: parent.width; height: 1; color: win.line }
                        Item {
                            width: parent.width
                            height: win.s.mode === "preserve" ? 48 : 75
                            clip: true
                            Behavior on height { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                            Copy { y: 10; visible: win.s.mode === "preserve"; width: parent.width; text: win.hasClip ? win.s.clip.details : "Source resolution and frame rate"; color: win.muted; font.pixelSize: 13 }
                            Row {
                                visible: win.s.mode !== "preserve"; spacing: 12; y: 6
                                width: parent.width
                                Column { width: (parent.width - 12) / 2; spacing: 7
                                    Copy { text: "Resolution"; color: win.muted; font.pixelSize: 13 }
                                    Pick {
                                        width: parent.width; enabled: !win.s.busy
                                        model: [{label:"Original",value:"original"},{label:"1080p",value:"1080",allowed:(win.source.short||0)>=1080},{label:"1440p",value:"1440",allowed:(win.source.short||0)>=1440},{label:"4K",value:"2160",allowed:(win.source.short||0)>=2160}]
                                        currentIndex: Math.max(0,indexOfValue(win.s.options.out_quality))
                                        onActivated: vanta.option("out_quality",currentValue)
                                    }
                                }
                                Column { width: (parent.width - 12) / 2; spacing: 7
                                    Copy { text: "Frame rate"; color: win.muted; font.pixelSize: 13 }
                                    Pick {
                                        width: parent.width; enabled: !win.s.busy
                                        model: [{label:"Original",value:"original"},{label:"30 fps",value:"30",allowed:(win.source.fps||0)>=30},{label:"60 fps",value:"60",allowed:(win.source.fps||0)>=60},{label:"120 fps",value:"120",allowed:(win.source.fps||0)>=119.8}]
                                        currentIndex: Math.max(0,indexOfValue(win.s.options.out_fps))
                                        onActivated: vanta.option("out_fps",currentValue)
                                    }
                                }
                            }
                        }
                        Item {
                            width: parent.width; height: win.s.mode === "standard" ? 95 : 0; clip: true
                            Behavior on height { NumberAnimation {duration: win.ms(270);easing.type:Easing.OutBack;easing.overshoot:.55} }
                            Column { width: parent.width; spacing: 8
                                Pick { width: parent.width; enabled: !win.s.busy; model: [{label:"Match source orientation",value:"auto"},{label:"Vertical",value:"vertical"},{label:"Horizontal",value:"horizontal"}]; currentIndex: Math.max(0,indexOfValue(win.s.options.out_orientation)); onActivated: vanta.option("out_orientation",currentValue) }
                                RowLayout { width: parent.width
                                    Copy { text: "Fix colours & HDR"; Layout.fillWidth: true; font.pixelSize: 14 }
                                    Toggle { checked: win.s.options.prep_color === "auto"; enabled: !win.s.busy; onClicked: vanta.option("prep_color",checked?"auto":"off") }
                                    Copy { text: "Sharpen"; font.pixelSize: 13 }
                                    Toggle { checked: win.s.options.sharpen; enabled: !win.s.busy; onClicked: vanta.option("sharpen",checked) }
                                }
                            }
                        }
                        Row {spacing:6;VantaGlyph {glyph:"bolt";width:16;y:2} Copy {text:"Fast start included";color:win.muted;font.pixelSize:14*win.fs}}
                        Row { spacing: 5
                            SpringButton { text: "Export plan"; quiet: true; implicitWidth: 125; enabled: win.hasClip; onClicked: { vanta.plan(); logs.open() } }
                            SpringButton { text: "Preview"; quiet: true; enabled: win.hasClip && !win.s.busy; onClicked: vanta.preview() }
                        }
                    }
                }
                Flickable {
                    x:22;y:93;width:parent.width-44;height:engineScroll.height;clip:true
                    visible:engineCard.ai;contentHeight:aiBody.height+16
                    ScrollBar.vertical:ScrollBar {}
                    Column {
                        id:aiBody;width:parent.width;spacing:14;enabled:!win.s.busy
                        opacity:engineCard.ai?1:0
                        Behavior on opacity {NumberAnimation {duration:win.ms(190)}}
                        Copy {text:"Real-ESRGAN";font.pixelSize:21;font.weight:Font.DemiBold}
                        Copy {text:"Model"; color:win.muted}
                        Pick {id:aiModel;width:parent.width;model:[{label:"Anime  ·  Animation and line art",value:"anime"},{label:"General  ·  Live action",value:"real"}]}
                        Copy {text:"Output resolution";color:win.muted}
                        Pick {id:aiSize;width:parent.width;model:[{label:"1080p",value:"1080"},{label:"1440p",value:"1440"},{label:"4K",value:"2160"}]}
                        Copy {width:parent.width;wrapMode:Text.Wrap;elide:Text.ElideNone;color:win.muted;font.pixelSize:14
                            text:"Choose a larger size than the source. Preserves aspect ratio and steady frame rates up to 120 fps. Saves an unpatched master. Choose your ECLIPSE method after upscaling."}
                        Copy {width:parent.width;wrapMode:Text.Wrap;elide:Text.ElideNone;color:win.accent;font.pixelSize:14
                            text:win.hasClip && win.source.short>=Number(aiSize.currentValue)?"Increase the output resolution.":"GPU processing can take several minutes."}
                    }
                }
                Column {
                    id: actionBox
                    property int elapsed:0
                    Timer {interval:1000;repeat:true;running:win.s.busy && !!win.s.metrics.stage
                        onRunningChanged:if(running)actionBox.elapsed=0
                        onTriggered:actionBox.elapsed++}
                    x: 22; width: parent.width - 44
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 22
                    spacing: 12
                    Copy { width: parent.width; visible:win.s.status!=="Ready"; text: win.s.status; color:win.s.phase==="Error"?"#ffb0b7":win.muted; font.pixelSize: 13; maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight }
                    Copy {
                        visible:!!win.s.metrics.stage && (win.s.busy || win.s.phase==="Completed")
                        width:parent.width;font.pixelSize:12;color:win.accent;wrapMode:Text.Wrap
                        text:{
                            let m=win.s.metrics,rate=parseFloat(m.speed),parts=[]
                            if(m.encoder)parts.push(m.encoder==="h264_qsv"?"Intel Quick Sync":m.encoder)
                            parts.push((win.s.busy?Math.max(actionBox.elapsed,m.seconds||0):m.seconds||0)+" s")
                            if(m.speed)parts.push(m.speed)
                            if(m.remaining>0 && rate>0)parts.push("~"+Math.ceil(m.remaining/rate)+" s encode left")
                            if(m.size)parts.push((m.size/1000000).toFixed(1)+" MB")
                            return parts.join("  ·  ")
                        }
                    }
                    Rectangle {
                        width: parent.width; height: 4; radius: 2; color: "#282a30"
                        visible: win.s.busy || win.s.progress > 0
                        Rectangle {
                            width: parent.width * Math.min(1,Math.max(0,win.s.progress)); height: 4; radius: 2; color: win.accent
                            Behavior on width { SmoothedAnimation { duration: win.ms(230); velocity: -1 } }
                        }
                    }
                    SpringButton {
                        width: parent.width; implicitHeight: 56; primary: true; size: 17
                        objectName:"exportButton";text: win.s.busy ? "Cancel  ·  " + Math.floor(win.s.progress * 100) + "%" : !win.hasClip ? "Add a video to begin" : engineCard.ai ? "Upscale video" : "Export video" + (win.clips.length > 1 ? "s" : "")
                        enabled: win.s.busy || (win.hasClip && win.clips.every(c=>!!c.source.width))
                        onClicked: win.s.busy ? vanta.cancel() : engineCard.ai ? vanta.upscale(aiModel.currentValue,Number(aiSize.currentValue)) : vanta.export()
                    }
                    Row { anchors.horizontalCenter: parent.horizontalCenter; spacing: 3
                        SpringButton { text: "Details"; implicitWidth:72; quiet: true; implicitHeight: 28; onClicked: logs.open() }
                        SpringButton { text: "Open folder"; implicitWidth:115; visible: !!win.s.output; quiet: true; implicitHeight: 28; onClicked: vanta.open_output() }
                        SpringButton { text: "Upload"; implicitWidth:80; visible: !!win.s.output; quiet: true; implicitHeight: 28; onClicked: vanta.upload() }
                    }
                }
            }
        }
        Surface {
            x: (1 - pages.slide) * pages.width; width: pages.width; height: pages.height
            enabled: win.page === 1
            ListView {
                id: exportList
                anchors.fill: parent; anchors.margins: 24; clip: true; spacing: 8
                model: win.s.history
                ScrollBar.vertical: ScrollBar {}
                Copy { anchors.centerIn: parent; visible: exportList.count===0
                    text: "Your finished videos will appear here."; color: win.muted }
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: exportList.width-12; height: 88; radius: 14; color: "#661e283c"
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 16; spacing: 10
                        ColumnLayout {
                            Layout.fillWidth: true
                            Copy { Layout.fillWidth:true; elide:Text.ElideMiddle; text:modelData.name; font.pixelSize:17; font.weight:Font.DemiBold }
                            Copy { Layout.fillWidth:true; elide:Text.ElideRight; color:win.muted; text:modelData.stamp+"   /   "+modelData.mode+"   /   "+modelData.details }
                        }
                        SpringButton { visible:modelData.mode==="AI master"; enabled:!win.s.busy; primary:true; text:"Patch"; onClicked:vanta.history_action(index,"patch") }
                        SpringButton { text:"Play"; onClicked:vanta.history_action(index,"play") }
                        SpringButton { text:"Folder"; onClicked:vanta.history_action(index,"folder") }
                    }
                }
            }
        }
        Surface {
            x: (2 - pages.slide) * pages.width; width: pages.width; height: pages.height
            enabled: win.page === 2
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 30; spacing: 18
                Copy { text: "TikTok link"; font.pixelSize: 21; font.weight: Font.Bold }
                RowLayout {
                    Layout.fillWidth: true; spacing: 12
                    Field { id: url; Layout.fillWidth: true; placeholderText: "Paste a TikTok link"; onAccepted: vanta.check(text,false) }
                    SpringButton { text: win.s.busy ? "Cancel" : "Check"; primary: true; enabled: win.s.busy || !!url.text.trim(); onClicked: win.s.busy ? vanta.cancel() : vanta.check(url.text,false) }
                }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    TextArea { text: win.s.checkText || "Available streams and their properties will appear here."; readOnly: true; wrapMode: Text.Wrap; color: "#dadce5"; font.pixelSize: 15; font.family: "Segoe UI"; background: Rectangle { color: "#121317"; radius: 20 } padding: 20; selectByMouse: true }
                }
                Row { spacing: 12
                    SpringButton { text: "Download best stream + inspect"; enabled: !win.s.busy && !!url.text; onClicked: vanta.check(url.text,true) }
                    SpringButton { text: "Cancel"; visible: win.s.busy; onClicked: vanta.cancel() }
                    Copy { text: win.s.status; color:win.s.phase==="Error"?"#ffb0b7":win.muted; topPadding: 13; width: 310 }
                }
            }
        }
    }
        }
    }
    Shortcut { sequence:"Ctrl+,"; enabled:win.entered && !logs.opened; onActivated:settings.open() }
    Modal {
        id:settings;objectName:"studioSettings"
        width:Math.min(win.width-36,906);height:Math.min(win.height-40,692)
        property int section:0
        property string error:""
        readonly property var sections:["Appearance","Motion","Performance","General","Export"]
        readonly property var rows:[
            [
             ["scale","UI scale","Workspace size. Scroll to reach enlarged panels.",75,150,5],
             ["density","Density","Space between workspace panels.",["Compact","Comfortable","Spacious"]],
             ["accent","Accent","Navigation, actions and selection highlights.",["Lunar","Iris","Sea glass","Sand","Starlight"]],
             ["fontSize","Text size","Labels and content in the workspace.",90,115,5],
             ["opacity","Glass opacity","Higher values darken the panels.",65,100,1],
             ["blur","Frost","Diffusion behind glass surfaces.",0,100,5],
             ["brightness","Background brightness","Adjust the light behind the workspace.",0,130,5],
             ["glow","Planet glow","Light scattered along the horizon.",0,150,5],
             ["stars","Star visibility","Control the brightness of distant stars.",0,100,5],
             ["background","Environment","The welcome planet always appears.",["Blue orbit","Violet dusk","Silver moon","Solid black"]],
             ["effects","Visual effects","Reflections, surface grain and dust.",0,100,5]
            ],
            [
             ["speed","Animation speed","Faster values shorten transitions.",60,150,5],
             ["reduced","Reduced motion","Use a short fade and stop decorative motion."],
             ["ambient","Background animation","Allow subtle surface rotation and drift."],
             ["particles","Particles","Show an extra layer of atmospheric dust."],
             ["parallax","Parallax","Move the camera slightly with the pointer.",0,100,5],
             ["intensity","Startup movement","Adjust camera rotation. Zero uses a fade.",0,100,5]
            ],
            [
             ["quality","Visual quality","Low disables live glass and ambient motion.",["Automatic","Low","Balanced","High"]],
             ["gpu","Hardware acceleration","Restart Vanta to change the renderer. Software uses a still background."],
             ["resolution","Background resolution","Scale the planet texture independently of text.",50,100,5],
             ["rate","Ambient frame limit","Only caps idle background updates.",["Automatic","15 fps","30 fps","60 fps"]],
             ["pause","Pause when inactive","Minimized windows always pause the scene."],
             ["saver","Resource saver","Use low detail, static lighting and solid panels."]
            ],
            [
             ["remember","Remember window","Restore size and position on launch."],
             ["notify","Export notifications","Flash the taskbar after a background export."],
             ["sound","Sound effects","Play a system sound when an export finishes."]
            ],[]
        ]
        function available(key){
            if(["blur","opacity"].includes(key))return !win.lite && win.pref.background!==3
            if(["quality","resolution","particles","effects","stars","glow","background"].includes(key) && win.software)return false
            if(["rate","pause","parallax","ambient"].includes(key) && (win.lite || win.pref.reduced))return false
            if(["parallax","pause","rate"].includes(key) && !win.pref.ambient)return false
            if(key==="particles" && win.lite)return false
            return true
        }
        onAboutToShow:{
            error=""
            trimStart.text=win.s.options.trim_start==null?"":String(win.s.options.trim_start)
            trimEnd.text=win.s.options.trim_end==null?"":String(win.s.options.trim_end)
        }
        RowLayout {
            anchors.fill:parent;spacing:24
            ColumnLayout {
                Layout.preferredWidth:180;Layout.maximumWidth:184;Layout.fillHeight:true;spacing:6
                Copy {text:"Preferences";font.pixelSize:24;font.weight:Font.DemiBold;bottomPadding:20}
                Repeater {
                    model:settings.sections
                    SpringButton {
                        required property int index
                        required property string modelData
                        objectName:"category"+index
                        Layout.fillWidth:true;Layout.maximumWidth:180;text:modelData;primary:settings.section===index;quiet:!primary
                        onClicked:{settings.section=index;list.contentY=0;unfold.restart()}
                    }
                }
                Item {Layout.fillHeight:true}
                Copy {text:"VANTA   /   "+prefs.version;font.pixelSize:12;color:win.muted;font.letterSpacing:1}
                Copy {text:"ECLIPSE Engine";font.pixelSize:13;color:win.accent}
            }
            Rectangle {Layout.fillHeight:true;implicitWidth:1;color:win.line}
            ColumnLayout {
                Layout.fillWidth:true;Layout.fillHeight:true;spacing:10
                Copy {text:settings.sections[settings.section];font.pixelSize:24;font.weight:Font.DemiBold}
                Flickable {
                    id:list;objectName:"prefList";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentHeight:prefColumn.height
                    boundsBehavior:Flickable.StopAtBounds
                    ScrollBar.vertical:ScrollBar {}
                    NumberAnimation {id:unfold;target:prefColumn;property:"y";from:14;to:0;duration:win.ms(245);easing.type:Easing.OutCubic}
                    Column {
                        id:prefColumn;width:list.width-14;spacing:10
                        Repeater {
                            model:settings.rows[settings.section]
                            delegate:Item {
                                id:entry;objectName:"row_"+key; required property var modelData
                                property string key:modelData[0]
                                property bool range:modelData.length===6
                                property bool select:modelData.length===4
                                width:parent.width;height:Math.max(76,caption.height+24)
                                enabled:settings.available(key);opacity:enabled?1:.45
                                Column {
                                    id:caption;anchors.verticalCenter:parent.verticalCenter;width:parent.width-212;spacing:4
                                    Copy {width:parent.width;text:entry.modelData[1];font.weight:Font.DemiBold}
                                    Copy {width:parent.width;text:entry.modelData[2];font.pixelSize:13;color:win.muted;wrapMode:Text.Wrap;elide:Text.ElideNone}
                                }
                                Rectangle {width:parent.width;height:1;color:win.line;anchors.bottom:parent.bottom}
                                Loader {
                                    anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter
                                    sourceComponent:entry.range?sliderControl:entry.select?choiceControl:switchControl
                                }
                                Component {id:switchControl
                                    Toggle {objectName:entry.key;Accessible.name:entry.modelData[1];checked:!!win.pref[entry.key];onClicked:prefs.set(entry.key,checked)}
                                }
                                Component {id:choiceControl
                                    Pick {objectName:entry.key;width:184;Accessible.name:entry.modelData[1]
                                        model:entry.modelData[3].map((s,i)=>({label:s,value:i}))
                                        currentIndex:win.pref[entry.key];onActivated:prefs.set(entry.key,currentIndex)}
                                }
                                Component {id:sliderControl
                                    Row { spacing:6
                                        Slider {
                                            id:adjust;objectName:entry.key;Accessible.name:entry.modelData[1];width:138;height:38
                                            from:entry.modelData[3];to:entry.modelData[4];stepSize:entry.modelData[5];snapMode:Slider.SnapAlways
                                            value:win.pref[entry.key];onMoved:prefs.set(entry.key,Math.round(value))
                                            background:Rectangle {x:adjust.leftPadding;y:17;width:adjust.availableWidth;height:4;radius:2;color:"#343b49"
                                                Rectangle {height:4;radius:2;color:win.accent;width:parent.width*adjust.visualPosition}}
                                            handle:Rectangle {
                                                x:adjust.leftPadding+adjust.visualPosition*(adjust.availableWidth-width);y:10
                                                width:18;height:18;radius:9;color:adjust.activeFocus?win.accent:"#edf1fa"
                                                scale:adjust.pressed?1.22:1;Behavior on scale {NumberAnimation {duration:win.ms(145);easing.type:Easing.OutCubic}}
                                            }
                                        }
                                        Copy {text:win.pref[entry.key]+"%";width:48;height:38;horizontalAlignment:Text.AlignRight;verticalAlignment:Text.AlignVCenter;font.pixelSize:14;color:win.accent}
                                    }
                                }
                            }
                        }
                        ColumnLayout {
                            visible:settings.section===3;width:parent.width;spacing:14
                            Copy {text:"Default export folder";font.weight:Font.DemiBold}
                            Copy {text:win.s.options.out_dir||"Next to each source video";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;color:win.muted}
                            Row {spacing:8
                                SpringButton {text:"Choose folder";enabled:!win.s.busy;onClicked:vanta.folder()}
                                SpringButton {text:"Use source folders";enabled:!win.s.busy;onClicked:vanta.source_folder()}
                            }
                            SpringButton {text:"Classic interface · English / العربية";enabled:!win.s.busy;onClicked:vanta.classic()}
                            SpringButton {text:"Restore interface defaults";onClicked:prefs.reset()}
                            Copy {text:"Keeps your encoder, folder and trim settings.";color:win.muted;font.pixelSize:13}
                        }
                        ColumnLayout {
                            visible:settings.section===4;width:parent.width;spacing:16;enabled:!win.s.busy
                            Copy {text:"Encoder";color:win.muted}
                            Pick { objectName:"encoder";Layout.fillWidth:true;model:[{label:"Automatic hardware selection",value:"auto"},{label:"Intel Quick Sync",value:"intel"},{label:"NVIDIA",value:"nvidia"},{label:"AMD",value:"amd"},{label:"CPU",value:"cpu"}]; currentIndex:Math.max(0,indexOfValue(win.s.options.prep_encoder)); onActivated:vanta.option("prep_encoder",currentValue) }
                            RowLayout {Layout.fillWidth:true
                                Copy {text:"Fast 4K encode";Layout.fillWidth:true}
                                Toggle {objectName:"fast4k";checked:win.s.options.fast_4k;onClicked:vanta.option("fast_4k",checked)}
                            }
                            Copy {text:"Intel 4K/120 · A faster preset can change fine detail.";color:win.muted;font.pixelSize:13}
                            Copy {visible:win.s.mode==="preserve";text:"HandBrake  /  Preserve Quality";font.weight:Font.DemiBold}
                            Copy {visible:win.s.mode==="preserve";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;font.pixelSize:13;color:win.muted
                                text:win.s.cli?"HandBrakeCLI found · "+win.s.cli:"HandBrakeCLI unavailable. Preserve will keep the source."}
                            Row {visible:win.s.mode==="preserve";spacing:6
                                SpringButton {text:"Locate CLI";onClicked:vanta.choose_cli()}
                                SpringButton {text:"Auto-detect";onClicked:vanta.option("handbrake","")}
                                SpringButton {text:"Download";onClicked:vanta.cli_download()}
                            }
                            Copy {text:"Trim range";color:win.muted}
                            RowLayout {Layout.fillWidth:true;spacing:12
                                Field {id:trimStart;objectName:"trimStart";Layout.fillWidth:true;placeholderText:"Start · seconds or mm:ss"}
                                Field {id:trimEnd;objectName:"trimEnd";Layout.fillWidth:true;placeholderText:"End · seconds or mm:ss"}
                            }
                            Copy {text:"Choose Done to apply the trim range.";color:win.muted;font.pixelSize:13}
                        }
                    }
                }
                RowLayout {Layout.fillWidth:true
                    Copy {Layout.fillWidth:true;text:settings.error || (win.software?"Software rendering · restart after changing acceleration":win.lite?"Low detail · live glass and motion paused":"");color:settings.error?"#fba6b1":win.muted;font.pixelSize:13;wrapMode:Text.Wrap}
                    SpringButton {text:"Done";objectName:"done";primary:true;onClicked:{
                        if(win.s.busy||vanta.trim(trimStart.text,trimEnd.text))settings.close()
                        else {settings.section=4;settings.error=win.s.status}
                    }}
                }
            }
        }
    }

    Modal {
        id: patchDialog
        property int count: 0
        width: Math.min(win.width-64,540); height: 374
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Copy { text:"Choose your patch"; font.pixelSize:26; font.weight:Font.DemiBold }
            Copy { Layout.fillWidth:true; wrapMode:Text.Wrap; color:win.muted
                text:patchDialog.count+" upscaled file(s) saved. Apply one method to this selection or return to Exports later." }
            Repeater {
                model:[["preserve","Preserve Quality   ·   Keep upscaled detail"],["smooth","Smooth Mobile   ·   Adaptive compression"],["standard","Standard   ·   Use current export settings"]]
                SpringButton {
                    required property var modelData
                    objectName:"patch_"+modelData[0]
                    Layout.fillWidth:true; implicitHeight:48; text:modelData[1]
                    onClicked:{patchDialog.close();win.page=0;vanta.patch(modelData[0])}
                }
            }
            SpringButton { Layout.alignment:Qt.AlignRight; text:"Decide later"; quiet:true; onClicked:{patchDialog.close();win.page=1} }
        }
    }
    Modal {
        id: logs
        width: Math.min(win.width-80,880)
        height: Math.min(win.height-100,600)
        ColumnLayout {
            anchors.fill: parent; spacing: 16
            Copy { text: "Processing details"; font.pixelSize: 26; font.weight: Font.Bold }
            ScrollView { Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                TextArea { readOnly: true; selectByMouse: true; text: win.s.log || "Your export plan and processing log will appear here."; color: "#d4d7e0"; font.family: "Consolas"; font.pixelSize: 13; wrapMode: Text.Wrap; background: Rectangle { color: "#101115"; radius: 12 } padding: 16 }
            }
            SpringButton { text: "Close"; Layout.alignment: Qt.AlignRight; onClicked: logs.close() }
        }
    }
    Modal {
        id: closeDialog
        Column { width: parent.width; spacing: 20
            Copy { text: "An operation is still running."; font.pixelSize: 23 }
            Copy { text: "Cancel it and close Vanta?"; color: win.muted }
            Row { spacing: 12
                SpringButton { text: "Keep working"; onClicked: closeDialog.close() }
                SpringButton { text: "Cancel and close"; primary: true; onClicked: { vanta.cancel(); win.hide(); closeDialog.close(); shutdown.start() } }
            }
        }
    }
    Timer { id: shutdown; interval: 150; repeat: true; onTriggered: if(!win.s.busy)Qt.quit() }
    SequentialAnimation {
        id: completePulse
        NumberAnimation { target: completionMark; property: "scale"; to: 1.2; duration: win.ms(100); easing.type: Easing.OutCubic }
        SpringAnimation { target: completionMark; property: "scale"; to: 1; spring: 4; damping: .24; epsilon: .001 }
    }
}
