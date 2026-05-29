var iframe = document.getElementById('iframe-id');
var vncConnected = false;
var noVNCInitialized = false;

const isGuacamole = instanceInfo.droplet.droplet_type != 'container';
const isKasmRuntime = instanceInfo.droplet.container_runtime_profile == 'kasm';

window.onload = function() {
	InitializeEventListeners();
	SideBarHandleInit();
	ReloadIFrame();
}

function ReloadIFrame() {
	var url = `/desktop/${instanceInfo.id}/vnc/vnc.html?`;
	if (!isGuacamole) {
		var websocketPath = isKasmRuntime
			? `desktop/${instanceInfo.id}/vnc/websockify`
			: `/desktop/${instanceInfo.id}/vnc/websockify`;
		// Kasm desktops do not reflow their root window/panel on KasmVNC
		// dynamic (server-side) resize: a remote resize grows/shrinks the
		// framebuffer while the desktop content stays in a small rectangle,
		// leaving the rest of the canvas black ("background only"). Scale the
		// framebuffer client-side instead and keep the server pinned to the
		// resolution written into ~/.vnc/kasmvnc.yaml at startup.
		var resizeMode = isKasmRuntime ? 'scale' : 'remote';
		url += `path=${encodeURIComponent(websocketPath)}&cursor=true&resize=${resizeMode}&autoconnect=true&reconnect=true&clipboard_up=true&clipboard_down=true&clipboard_seamless=true&toggle_control_panel=null`;
	} 
	else {
		url += `instance_id=${instanceInfo.id}&guac_token=${instanceInfo.guac_token}`;
	}

	iframe.src = url;
}

function InitializeEventListeners() {
	console.log("Initializing event listeners...");
	if (window.addEventListener) {
		window.addEventListener("message", receiveMessage, false);
		window.addEventListener("connection_state", receiveMessage, false);
	} else if (window.attachEvent) {
		window.attachEvent("message", receiveMessage);
	}
}

function receiveMessage(event) {
	console.log(event.data);

	if (event.data.action == 'connection_state') {
		if (event.data.value == 'connected') {
			OnVNCSuccess();
		}
		else if (event.data.value == 'connecting') {
			vncConnected = false;
			ShowLoadingScreen("Connecting...");
		}
		else if (event.data.value == 'reconnecting') {
			vncConnected = false;
			ShowLoadingScreen("Reconnecting...");
		}
		else {
			vncConnected = false;
			document.querySelector('.sidebar').style.display = 'none';
		}
	} else if (event.data.action == 'enable_audio') { //This triggers when the user clicks the canvas, so we are going to use it to hide the sidebar
		if (event.data.value === null) {
			toggleSidebar("hide");
		}
	} else if (event.data.action == 'noVNC_initialized') {
		noVNCInitialized = true;
		if (!isKasmRuntime) {
			HideLoadingScreen();
		}
	} else if (event.data.action == 'togglenav') {
		toggleSidebar();
	}
}

iframe.onload = function() {
	let attempts = 0;
	const maxAttempts = 10;

	function waitForVNCReady() {
		if (vncConnected) {
			return;
		}

		if (IsVNCConnected()) {
			OnVNCSuccess();
			return;
		}

		if (IsNoVNCInitialized()) {
			noVNCInitialized = true;
			if (!isKasmRuntime) {
				HideLoadingScreen();
				return;
			}
		}

		attempts += 1;
		if (attempts >= maxAttempts) {
			console.log("iframe not loaded, reloading...");
			iframe.src = iframe.src;
			return;
		}

		setTimeout(waitForVNCReady, 500);
	}

	setTimeout(waitForVNCReady, 100);
}

function IsVNCConnected() {
	if (iframe == null || iframe.contentDocument == null) {
		return false;
	}

	try {
		var iframeDocument = iframe.contentDocument;
		var iframeTitle = iframeDocument.title || "";
		if (isGuacamole) {
			return iframeTitle.includes("Guacamole");
		}

		var iframeRoot = iframeDocument.documentElement;
		return iframeTitle.includes("KasmVNC") &&
			iframeRoot != null &&
			iframeRoot.classList.contains("noVNC_connected");
	} catch (error) {
		return false;
	}
}

function IsNoVNCInitialized() {
	if (iframe == null || iframe.contentDocument == null) {
		return false;
	}

	try {
		var iframeDocument = iframe.contentDocument;
		var iframeTitle = iframeDocument.title || "";
		var iframeRoot = iframeDocument.documentElement;
		return iframeTitle.includes("KasmVNC") &&
			iframeRoot != null &&
			!iframeRoot.classList.contains("noVNC_loading");
	} catch (error) {
		return false;
	}
}


function OnVNCSuccess() {
	if (vncConnected) {
		return;
	}
	vncConnected = true;

	HideLoadingScreen();

	//Show the sidebar
	document.querySelector('.sidebar').style.display = 'flex';

	iframeFocus();

	if (isGuacamole) return;

	var iframeDocument = iframe.contentDocument;
	if (iframeDocument == null) {
		return;
	}

	//quality select
	var qualitySelect = document.getElementById('control-quality-select');
	var iframeQualitySelect = iframeDocument.getElementById('noVNC_setting_video_quality');
	if (qualitySelect != null && iframeQualitySelect != null) {
		qualitySelect.value = iframeQualitySelect.value;

		qualitySelect.addEventListener('change', function() {
			iframeQualitySelect.value = qualitySelect.value;
			iframeQualitySelect.dispatchEvent(new Event('change'));
		});
	}

	//game mode checkbox
	var gameModeCheckbox = document.getElementById('control-game-mode');
	var iframeGameModeButton = iframeDocument.getElementById('noVNC_game_mode_button');
	if (gameModeCheckbox != null && iframeGameModeButton != null) {
		gameModeCheckbox.addEventListener('change', function() {
			iframeGameModeButton.click();
			document.getElementById('control-game-mode-check').classList.toggle('fa-check');

			if (document.getElementById('control-game-mode-check').classList.contains('fa-check')) {
				toggleSidebar();
			}
		});
	}

	//enable audio
	ToggleAudioButton();
}

//refocus iframe
var iframeFocus = function() {
	// Do not refocus if focus is on an input field
	var focused = document.activeElement;
	if (focused && focused !== document.body)
		return;

	// Ensure iframe is focused
	iframe.focus();
};

// Focus iframe when clicked
document.addEventListener('click', iframeFocus);
document.addEventListener('keydown', iframeFocus);

var audioPlayer;
function AudioInit() {
	var url = new URL(iframe.src);
	var protocol = url.protocol == 'https:' ? 'wss:' : 'ws:';
	
	//destroy previous audio player if it exists
	if (audioPlayer != null) {
		AudioStop();
	}

	audioPlayer = new JSMpeg.Player(protocol + '//' + url.host + `/desktop/${instanceInfo.id}/audio/`, {
		audio: true,
		video: false,
		maxAudioLag: 0.25,
	});
	console.log("Audio: Connected to audio websocket.");
}

function AudioStop() {
	try {
		audioPlayer.stop();
		audioPlayer.destroy();
		audioPlayer = null;
	} catch (error) {}
	console.log("Audio: Disconnected from audio websocket.");
}

function ToggleAudioButton() {
	var audioCheckbox = document.getElementById('control-audio');
	var audioIcon = document.getElementById('control-audio-check');
	audioCheckbox.checked = !audioCheckbox.checked;

	if (audioCheckbox.checked) {
		AudioInit();
		audioIcon.classList.add('fa-check');
	} else {
		AudioStop();
		audioIcon.classList.remove('fa-check');
	}
}

if (!isGuacamole)
{
	//Downloads
	var currentDownloadPath = '';
	function FetchDownloads(path = '') {
		currentDownloadPath = path;

		var url = `/desktop/${instanceInfo.id}/vnc/Downloads/Downloads/` + path;
		var xhr = new XMLHttpRequest();
		xhr.open("GET", url, true);
		xhr.setRequestHeader("Content-Type", "application/json");
		xhr.onreadystatechange = function () {
			if (xhr.readyState === 4) {
				//parse downloads by getting the a tags
				var parser = new DOMParser();
				var html = parser.parseFromString(xhr.responseText, 'text/html');
				var downloads = [];
				var aTags = html.getElementsByTagName('a');

				for (var i = 0; i < aTags.length; i++) {
					var aTag = aTags[i];
					var download = {
						name: aTag.innerText,
						url: url + aTag.innerText,
						isDirectory: aTag.innerText.endsWith('/')
					};
					downloads.push(download);
				}
				var downloadSection = document.getElementById('download-section');
				downloadSection.innerHTML = '';

				if (path != '' && path != '/') {
					//get parent directory
					var parentPath = path.split('/').slice(0, -2).join('/') + '/';

					downloadSection.innerHTML += `
					<a onclick="FetchDownloads('${parentPath}')"><i class="fa fa-arrow-left"></i> ..</a>
					`
				}

				if (downloads.length == 0) {
					downloadSection.innerHTML += '<p>No files found.</p>';
					return;
				}

				for (var i = 0; i < downloads.length; i++) {
					var download = downloads[i];
					
					if (download.isDirectory) {
						downloadSection.innerHTML += `
						<a onclick="FetchDownloads('${path + download.name}')"><i class="fa fa-folder"></i> ${download.name}</a>
						`
					} else {
						downloadSection.innerHTML += `
						<a download href="${download.url}"><i class="fa fa-file"></i> ${download.name}</a>
						`
					}
				}
			}
		};
		xhr.send();
	}

	//Uploads
	Dropzone.autoDiscover = false;
	let myDropzone = new Dropzone("#upload-section-main", {
		url: `/desktop/${instanceInfo.id}/uploads/upload`,
		forceChunking: true,
		chunking: true,
		chunkSize: 10000000, //10MB
		parallelUploads: 20,
		maxFilesize: 16000000, //16GB
		autoProcessQueue: true,
		createImageThumbnails: false,
		clickable: true,
		previewTemplate: `
		<div class="dz-preview dz-file-preview">
			<div class="dz-details">
				<div class="dz-filename"><span data-dz-name></span></div>
				<div class="dz-size" data-dz-size></div>
			</div>
			<div class="dz-progress"><span class="dz-upload" data-dz-uploadprogress></span></div>
			<div class="dz-error-message"><span data-dz-errormessage></span></div>
		</div>
		`,
		init: function() {
			this.on("success", function(file, response) {
				setTimeout(() => {
					file.previewElement.remove();
				}, 3500);
			});
		}
	});
}

function SideBarHandleInit() {
	const handle = document.getElementById('sidebar-handle');
	let isDragging = false;
	let offsetY = 0;
	let dragStartY = 0;
	let dragMoved = false;

	handle.addEventListener('pointerdown', function(e) {
		isDragging = true;
		offsetY = e.clientY - handle.getBoundingClientRect().top;
		dragStartY = e.clientY;
		dragMoved = false;
		handle.setPointerCapture(e.pointerId);
		document.body.style.userSelect = 'none';
	});

	handle.addEventListener('pointermove', function(e) {
		if (!isDragging) return;
		const sidebarRect = sidebar.getBoundingClientRect();
		let newTop = e.clientY - sidebarRect.top - offsetY;
		const minTop = 0;
		const maxTop = sidebar.offsetHeight - handle.offsetHeight;
		if (newTop < minTop) newTop = minTop;
		if (newTop > maxTop) newTop = maxTop;
		handle.style.top = newTop + 'px';
		if (Math.abs(e.clientY - dragStartY) > 3) dragMoved = true;
	});

	handle.addEventListener('pointerup', function(e) {
		isDragging = false;
		handle.releasePointerCapture(e.pointerId);
		document.body.style.userSelect = '';
	});

	handle.addEventListener('click', function(e) {
		if (dragMoved) {
			e.preventDefault();
			e.stopPropagation();
			return;
		}
		toggleSidebar();
	});
}