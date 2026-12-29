import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const CATEGORY_META = [
  { id: 'all', label: '전체' },
  { id: 'robotics', label: 'AMR & 로봇' },
  { id: 'automotive', label: '자동차' },
  { id: 'historical', label: '중세 메커니즘 (HM)' },
  { id: 'retro', label: '레트로 메커니즘 (RM)' },
  { id: 'components', label: 'CAD 부품' },
];

const state = {
  models: [],
  simulations: [],
  filtered: [],
  activeModel: null,
  activeCategory: 'all',
  activeSource: 'all',
  searchQuery: '',
  sortBy: 'featured',
  wireframe: false,
  autoRotate: true,
  showGrid: true,
  lightStudio: false,
  animPlaying: true,
  loadToken: 0,
};

// DOM References
const els = {
  navTabs: document.querySelectorAll('.nav-tab'),
  viewModels: document.getElementById('view-models'),
  viewSims: document.getElementById('view-sims'),
  navModelsCount: document.getElementById('nav-models-count'),
  navSimsCount: document.getElementById('nav-sims-count'),
  metricTotal: document.getElementById('metric-total'),
  metricGithub: document.getElementById('metric-github'),
  metricDrive: document.getElementById('metric-drive'),
  viewportShell: document.getElementById('viewport-shell'),
  canvasWrap: document.getElementById('viewer-canvas-wrap'),
  loadingOverlay: document.getElementById('viewer-loading'),
  loadingText: document.getElementById('loading-text'),
  loadingProgress: document.getElementById('loading-progress'),
  errorOverlay: document.getElementById('viewer-error'),
  errorMsg: document.getElementById('viewer-error-msg'),
  retryBtn: document.getElementById('btn-retry-load'),
  hudIndex: document.getElementById('hud-model-index'),
  btnPrev: document.getElementById('btn-prev-model'),
  btnNext: document.getElementById('btn-next-model'),
  btnScreenshot: document.getElementById('btn-screenshot'),
  btnFullscreen: document.getElementById('btn-fullscreen'),
  camBtns: document.querySelectorAll('[data-cam]'),
  toggleRotate: document.getElementById('toggle-rotate'),
  toggleWireframe: document.getElementById('toggle-wireframe'),
  toggleGrid: document.getElementById('toggle-grid'),
  toggleStudioBg: document.getElementById('toggle-studio-bg'),
  animControls: document.getElementById('anim-controls'),
  animToggle: document.getElementById('btn-anim-toggle'),
  animSelect: document.getElementById('anim-clip-select'),
  inspectorBadges: document.getElementById('inspector-badges'),
  inspectorTitle: document.getElementById('inspector-title'),
  inspectorSubtitle: document.getElementById('inspector-subtitle'),
  inspectorDesc: document.getElementById('inspector-desc'),
  specMeshes: document.getElementById('spec-meshes'),
  specTris: document.getElementById('spec-tris'),
  specBounds: document.getElementById('spec-bounds'),
  specSize: document.getElementById('spec-size'),
  inspectorTags: document.getElementById('inspector-tags'),
  btnOpenLiveSim: document.getElementById('btn-open-live-sim'),
  btnSourceLink: document.getElementById('btn-source-link'),
  btnDownloadGlb: document.getElementById('btn-download-glb'),
  inspectorAnimBadge: document.getElementById('inspector-anim-badge'),
  categoryTabs: document.getElementById('category-tabs'),
  sourceBtns: document.querySelectorAll('.source-seg-btn'),
  searchInput: document.getElementById('search-input'),
  sortSelect: document.getElementById('sort-select'),
  modelGrid: document.getElementById('model-grid'),
  simGrid: document.getElementById('sim-grid'),
  simModal: document.getElementById('sim-modal'),
  simModalTitle: document.getElementById('sim-modal-title'),
  simModalExternal: document.getElementById('sim-modal-external'),
  simModalClose: document.getElementById('sim-modal-close'),
  simModalIframe: document.getElementById('sim-modal-iframe'),
  localFileInput: document.getElementById('local-file-input'),
  openLocalBtn: document.getElementById('open-local-btn'),
  footerUpdated: document.getElementById('footer-updated'),
};

// Three.js Studio Engine
let renderer, scene, camera, controls, pmremGenerator;
let currentRoot = null;
let mixer = null;
let activeAction = null;
let currentClips = [];
let gridHelper = null;
let floorRing = null;
let shadowFloor = null;
let framingRadius = 2.5;
let framingTarget = new THREE.Vector3(0, 0.7, 0);
let camAnim = null;
const clock = new THREE.Clock();

const gltfLoader = new GLTFLoader();
const stlLoader = new STLLoader();
const objLoader = new OBJLoader();

function initThreeStudio() {
  const width = els.canvasWrap.clientWidth || 800;
  const height = els.canvasWrap.clientHeight || 540;

  renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: false,
    preserveDrawingBuffer: true,
    powerPreference: 'high-performance',
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  els.canvasWrap.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  scene.background = new THREE.Color('#101318');

  pmremGenerator = new THREE.PMREMGenerator(renderer);
  const envTex = pmremGenerator.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = envTex;

  camera = new THREE.PerspectiveCamera(40, width / height, 0.01, 2000);
  camera.position.set(3.2, 2.2, 3.6);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.065;
  controls.autoRotate = state.autoRotate;
  controls.autoRotateSpeed = 0.85;
  controls.maxDistance = 120;
  controls.minDistance = 0.05;

  // Stop automated camera lerp if user grabs controls
  controls.addEventListener('start', () => {
    camAnim = null;
  });

  // Studio Lighting Rig
  const hemi = new THREE.HemisphereLight(0xf3f6fc, 0x20242c, 0.55);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xfff6ea, 1.85);
  keyLight.position.set(5, 8, 6);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.bias = -0.0005;
  scene.add(keyLight);

  const rimLight = new THREE.DirectionalLight(0x9dc2eb, 0.85);
  rimLight.position.set(-6, 4, -5);
  scene.add(rimLight);

  // Studio Floor & Technical Grid
  gridHelper = new THREE.GridHelper(12, 24, 0x3b4252, 0x222731);
  gridHelper.position.y = 0;
  gridHelper.material.opacity = 0.5;
  gridHelper.material.transparent = true;
  scene.add(gridHelper);

  const ringGeo = new THREE.RingGeometry(2.15, 2.18, 96);
  ringGeo.rotateX(-Math.PI / 2);
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0xd99b43,
    transparent: true,
    opacity: 0.22,
    side: THREE.DoubleSide,
  });
  floorRing = new THREE.Mesh(ringGeo, ringMat);
  floorRing.position.y = 0.002;
  scene.add(floorRing);

  const shadowMat = new THREE.ShadowMaterial({ opacity: 0.26 });
  shadowFloor = new THREE.Mesh(new THREE.PlaneGeometry(30, 30), shadowMat);
  shadowFloor.rotation.x = -Math.PI / 2;
  shadowFloor.position.y = -0.001;
  shadowFloor.receiveShadow = true;
  scene.add(shadowFloor);

  // Resize observer
  const ro = new ResizeObserver(() => {
    const w = els.canvasWrap.clientWidth;
    const h = els.canvasWrap.clientHeight;
    if (!w || !h) return;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  });
  ro.observe(els.canvasWrap);

  els.canvasWrap.addEventListener('dblclick', () => setCameraPreset('iso'));

  animate();
}

function animate() {
  requestAnimationFrame(animate);
  const dt = Math.min(clock.getDelta(), 0.1);

  if (mixer && state.animPlaying) {
    mixer.update(dt);
  }

  if (camAnim) {
    camAnim.t = Math.min(1, camAnim.t + dt * 3.2);
    const ease = 1 - Math.pow(1 - camAnim.t, 3);
    camera.position.lerpVectors(camAnim.fromPos, camAnim.toPos, ease);
    controls.target.lerpVectors(camAnim.fromTarget, camAnim.toTarget, ease);
    if (camAnim.t >= 1) camAnim = null;
  }

  controls.update();
  renderer.render(scene, camera);
}

function disposeCurrentModel() {
  if (mixer) {
    mixer.stopAllAction();
    mixer = null;
  }
  activeAction = null;
  currentClips = [];
  els.animControls.hidden = true;
  els.inspectorAnimBadge.textContent = '';

  if (!currentRoot) return;
  scene.remove(currentRoot);
  currentRoot.traverse((obj) => {
    if (obj.isMesh) {
      obj.geometry?.dispose();
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      mats.forEach((m) => {
        if (!m) return;
        for (const key of Object.keys(m)) {
          const val = m[key];
          if (val && val.isTexture) val.dispose();
        }
        m.dispose();
      });
    }
  });
  currentRoot = null;
}

function normalizeAndMount(object3D, animations = [], isUntexturedMesh = false) {
  disposeCurrentModel();

  const wrapper = new THREE.Group();
  wrapper.add(object3D);

  const cadFallbackMat = new THREE.MeshStandardMaterial({
    color: 0xbac4d0,
    metalness: 0.62,
    roughness: 0.34,
  });

  let meshCount = 0;
  let triCount = 0;
  object3D.traverse((child) => {
    if (child.isMesh) {
      meshCount += 1;
      child.castShadow = true;
      child.receiveShadow = true;
      if (isUntexturedMesh || !child.material) {
        child.material = cadFallbackMat.clone();
      }
      const mats = Array.isArray(child.material) ? child.material : [child.material];
      mats.forEach((m) => {
        m.wireframe = state.wireframe;
      });
      const geom = child.geometry;
      if (geom) {
        if (geom.index) triCount += geom.index.count / 3;
        else if (geom.attributes?.position) triCount += geom.attributes.position.count / 3;
      }
    }
  });

  // Compute bounding box & normalize scale to comfortable ~3.2 studio units
  const box = new THREE.Box3().setFromObject(wrapper);
  const rawSize = new THREE.Vector3();
  const rawCenter = new THREE.Vector3();
  box.getSize(rawSize);
  box.getCenter(rawCenter);

  const maxDim = Math.max(rawSize.x, rawSize.y, rawSize.z, 0.0001);
  const targetMaxDim = 3.2;
  const scale = targetMaxDim / maxDim;

  object3D.scale.multiplyScalar(scale);
  object3D.position.set(
    -rawCenter.x * scale,
    -box.min.y * scale,
    -rawCenter.z * scale
  );

  // Re-evaluate final bounds after normalization
  const normBox = new THREE.Box3().setFromObject(wrapper);
  const normSize = new THREE.Vector3();
  const normCenter = new THREE.Vector3();
  normBox.getSize(normSize);
  normBox.getCenter(normCenter);

  framingRadius = Math.max(normSize.length() * 0.5, 0.6);
  framingTarget.copy(normCenter);

  // Scale studio floor ring proportionally
  const ringScale = Math.max(0.85, Math.min(2.2, Math.max(normSize.x, normSize.z) * 0.34));
  floorRing.scale.setScalar(ringScale);

  currentRoot = wrapper;
  scene.add(currentRoot);

  // Setup animation clips if present
  if (animations && animations.length > 0) {
    mixer = new THREE.AnimationMixer(object3D);
    currentClips = animations;
    els.animSelect.innerHTML = '';
    animations.forEach((clip, idx) => {
      const opt = document.createElement('option');
      opt.value = String(idx);
      opt.textContent = clip.name || `Clip ${idx + 1}`;
      els.animSelect.appendChild(opt);
    });
    playClip(0);
    els.animControls.hidden = false;
    els.inspectorAnimBadge.textContent = `애니메이션 ${animations.length}개`;
  }

  setCameraPreset('iso', false);

  return {
    meshes: meshCount,
    triangles: Math.round(triCount),
    bounds: [
      Number(rawSize.x.toFixed(3)),
      Number(rawSize.y.toFixed(3)),
      Number(rawSize.z.toFixed(3)),
    ],
  };
}

function playClip(index) {
  if (!mixer || !currentClips[index]) return;
  if (activeAction) activeAction.stop();
  activeAction = mixer.clipAction(currentClips[index]);
  activeAction.reset().play();
  state.animPlaying = true;
  els.animToggle.textContent = '❚❚ 일시정지';
  els.animToggle.classList.add('active');
}

function setCameraPreset(preset, animateTransition = true) {
  const r = framingRadius;
  const dist = r * 2.45;
  let offset;
  switch (preset) {
    case 'front':
      offset = new THREE.Vector3(0, r * 0.18, dist);
      break;
    case 'side':
      offset = new THREE.Vector3(dist, r * 0.18, 0);
      break;
    case 'top':
      offset = new THREE.Vector3(0.01, dist * 1.15, 0.01);
      break;
    case 'iso':
    case 'reset':
    default:
      offset = new THREE.Vector3(0.78, 0.48, 0.92).normalize().multiplyScalar(dist);
      break;
  }

  const toPos = framingTarget.clone().add(offset);
  const toTarget = framingTarget.clone();

  els.camBtns.forEach((b) => {
    b.classList.toggle('active', b.dataset.cam === (preset === 'reset' ? 'iso' : preset));
  });

  if (!animateTransition) {
    camAnim = null;
    camera.position.copy(toPos);
    controls.target.copy(toTarget);
    controls.update();
    return;
  }

  camAnim = {
    t: 0,
    fromPos: camera.position.clone(),
    toPos,
    fromTarget: controls.target.clone(),
    toTarget,
  };
}

function showLoading(label, pct = 0) {
  els.errorOverlay.hidden = true;
  els.loadingOverlay.hidden = false;
  els.loadingText.textContent = label;
  els.loadingProgress.style.width = `${Math.max(5, Math.min(100, pct))}%`;
}

function hideLoading() {
  els.loadingOverlay.hidden = true;
}

function showError(msg) {
  hideLoading();
  els.errorMsg.textContent = msg;
  els.errorOverlay.hidden = false;
}

function loadUrlWithLoader(url, extHint, onProgress) {
  const lower = (extHint || url).toLowerCase();
  return new Promise((resolve, reject) => {
    if (lower.endsWith('.stl')) {
      stlLoader.load(
        url,
        (geometry) => {
          geometry.computeVertexNormals();
          const mesh = new THREE.Mesh(geometry);
          mesh.rotation.x = -Math.PI / 2;
          resolve({ scene: mesh, animations: [], isUntextured: true });
        },
        onProgress,
        reject
      );
    } else if (lower.endsWith('.obj')) {
      objLoader.load(
        url,
        (group) => resolve({ scene: group, animations: [], isUntextured: true }),
        onProgress,
        reject
      );
    } else {
      gltfLoader.load(
        url,
        (gltf) => resolve({ scene: gltf.scene, animations: gltf.animations || [], isUntextured: false }),
        onProgress,
        reject
      );
    }
  });
}

async function selectModel(model, updateHash = true) {
  state.activeModel = model;
  const token = ++state.loadToken;

  renderInspector(model);
  updateActiveCardHighlight();
  updateHudIndex();

  if (updateHash && model.id && !model.isLocal) {
    history.replaceState(null, '', `#model=${encodeURIComponent(model.id)}`);
  }

  const urlsToTry = [model.modelUrl, model.fallbackUrl].filter(Boolean);
  let lastErr = null;

  for (let i = 0; i < urlsToTry.length; i++) {
    const url = urlsToTry[i];
    showLoading(i === 0 ? `${model.title} 불러오는 중...` : '대체 미러에서 다시 불러오는 중...', 12);
    try {
      const result = await loadUrlWithLoader(url, model.extHint || url, (evt) => {
        if (token !== state.loadToken) return;
        if (evt.lengthComputable && evt.total > 0) {
          const pct = Math.round((evt.loaded / evt.total) * 100);
          els.loadingProgress.style.width = `${pct}%`;
          els.loadingText.textContent = `${model.title} (${pct}%)`;
        }
      });
      if (token !== state.loadToken) return;
      const liveStats = normalizeAndMount(result.scene, result.animations, result.isUntextured);
      if (model.isLocal) {
        model.stats = { ...model.stats, ...liveStats };
        renderInspector(model);
      }
      hideLoading();
      return;
    } catch (err) {
      lastErr = err;
    }
  }

  if (token === state.loadToken) {
    showError(
      `3D 파일을 불러오지 못했습니다 (${lastErr?.message || 'Network/CORS error'}). 아래 원본 링크에서 직접 확인할 수 있습니다.`
    );
  }
}

function formatBytes(bytes) {
  if (!bytes) return '-';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatBounds(bounds) {
  if (!bounds || bounds.length !== 3 || bounds.every((v) => !v)) return '-';
  return bounds.map((v) => Number(v).toFixed(2)).join(' × ');
}

function renderInspector(model) {
  const srcLabel =
    model.source === 'github'
      ? 'GitHub'
      : model.source === 'gdrive'
        ? 'Google Drive'
        : 'Local File';

  els.inspectorBadges.innerHTML = `
    <span class="source-badge ${model.source}">${srcLabel}</span>
    <span class="format-badge">${model.format || '3D'}</span>
    ${model.repo ? `<span class="format-badge">${model.repo}</span>` : ''}
  `;

  els.inspectorTitle.textContent = model.title;
  els.inspectorSubtitle.textContent = model.subtitle || '';
  els.inspectorDesc.textContent = model.description || '';

  const st = model.stats || {};
  els.specMeshes.textContent = st.meshes ? `${st.meshes.toLocaleString()}개` : '-';
  els.specTris.textContent = st.triangles ? `${st.triangles.toLocaleString()}` : '-';
  els.specBounds.textContent = formatBounds(st.bounds);
  els.specSize.textContent = formatBytes(st.fileSizeBytes);

  els.inspectorTags.innerHTML = (model.tags || [])
    .map((t) => `<span class="tag-chip">#${escapeHtml(t)}</span>`)
    .join('');

  if (model.liveSimUrl) {
    els.btnOpenLiveSim.hidden = false;
    els.btnOpenLiveSim.onclick = () => openSimModal(model.title, model.liveSimUrl);
  } else {
    els.btnOpenLiveSim.hidden = true;
  }

  if (model.sourceUrl) {
    els.btnSourceLink.href = model.sourceUrl;
    els.btnSourceLink.textContent = model.source === 'gdrive' ? 'Drive 원본' : 'GitHub 원본';
    els.btnSourceLink.style.display = '';
  } else {
    els.btnSourceLink.style.display = 'none';
  }

  if (model.modelUrl && !model.isLocal) {
    els.btnDownloadGlb.href = model.modelUrl;
    els.btnDownloadGlb.style.display = '';
  } else {
    els.btnDownloadGlb.style.display = 'none';
  }
}

function updateHudIndex() {
  if (!state.activeModel || state.activeModel.isLocal) {
    els.hudIndex.textContent = 'LOCAL';
    return;
  }
  const idx = state.filtered.findIndex((m) => m.id === state.activeModel.id);
  if (idx >= 0) {
    els.hudIndex.textContent = `${String(idx + 1).padStart(2, '0')} / ${String(state.filtered.length).padStart(2, '0')}`;
  } else {
    const allIdx = state.models.findIndex((m) => m.id === state.activeModel.id);
    els.hudIndex.textContent = `${String(allIdx + 1).padStart(2, '0')} / ${String(state.models.length).padStart(2, '0')}`;
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function renderCategoryTabs() {
  const counts = { all: state.models.length };
  state.models.forEach((m) => {
    counts[m.category] = (counts[m.category] || 0) + 1;
  });

  els.categoryTabs.innerHTML = CATEGORY_META.filter((c) => c.id === 'all' || counts[c.id])
    .map(
      (c) => `
      <button type="button" class="filter-tab ${state.activeCategory === c.id ? 'active' : ''}" data-category="${c.id}" role="tab" aria-selected="${state.activeCategory === c.id}">
        <span>${c.label}</span>
        <span class="tab-cnt">${counts[c.id] || 0}</span>
      </button>
    `
    )
    .join('');

  els.categoryTabs.querySelectorAll('.filter-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeCategory = btn.dataset.category;
      renderCategoryTabs();
      applyFiltersAndRender();
    });
  });
}

function applyFiltersAndRender() {
  const q = state.searchQuery.trim().toLowerCase();
  let list = state.models.filter((m) => {
    if (state.activeCategory !== 'all' && m.category !== state.activeCategory) return false;
    if (state.activeSource !== 'all' && m.source !== state.activeSource) return false;
    if (q) {
      const hay = `${m.title} ${m.subtitle} ${m.description} ${(m.tags || []).join(' ')} ${m.repo || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  list = [...list].sort((a, b) => {
    if (state.sortBy === 'name') return a.title.localeCompare(b.title, 'ko');
    if (state.sortBy === 'tris') return (b.stats?.triangles || 0) - (a.stats?.triangles || 0);
    if (state.sortBy === 'size') return (a.stats?.fileSizeBytes || 0) - (b.stats?.fileSizeBytes || 0);
    // featured first
    if (a.featured !== b.featured) return a.featured ? -1 : 1;
    return 0;
  });

  state.filtered = list;
  renderModelGrid();
  updateHudIndex();
}

function renderModelGrid() {
  if (state.filtered.length === 0) {
    els.modelGrid.innerHTML = `<div class="empty-state">조건에 맞는 3D 모델이 없습니다. 검색어나 필터를 초기화해 보세요.</div>`;
    return;
  }

  els.modelGrid.innerHTML = state.filtered
    .map((m) => {
      const isActive = state.activeModel && state.activeModel.id === m.id;
      const srcLabel = m.source === 'github' ? 'GitHub' : 'Drive';
      const tris = m.stats?.triangles ? `${(m.stats.triangles / 1000).toFixed(1)}k tris` : '-';
      const sz = formatBytes(m.stats?.fileSizeBytes);
      return `
        <button type="button" class="model-card ${isActive ? 'active' : ''}" data-model-id="${escapeHtml(m.id)}">
          <div class="card-thumb-wrap">
            <img class="card-thumb" src="${escapeHtml(m.thumbnail)}" alt="${escapeHtml(m.title)} 3D 프리뷰" loading="lazy" />
            <div class="card-thumb-badges">
              <span class="card-pill ${m.source}">${srcLabel}</span>
              <span class="card-pill fmt">${escapeHtml(m.format)}</span>
            </div>
            ${m.liveSimUrl ? '<span class="card-live-dot">LIVE SIM</span>' : ''}
          </div>
          <div class="card-body">
            <h3 class="card-title">${escapeHtml(m.title)}</h3>
            <p class="card-sub">${escapeHtml(m.subtitle)}</p>
            <div class="card-footer">
              <span>${tris}</span>
              <span>${sz}</span>
            </div>
          </div>
        </button>
      `;
    })
    .join('');

  els.modelGrid.querySelectorAll('.model-card').forEach((card) => {
    card.addEventListener('click', () => {
      const found = state.models.find((m) => m.id === card.dataset.modelId);
      if (found) {
        selectModel(found);
        document.getElementById('studio-stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });
  });
}

function updateActiveCardHighlight() {
  els.modelGrid.querySelectorAll('.model-card').forEach((card) => {
    card.classList.toggle('active', state.activeModel && card.dataset.modelId === state.activeModel.id);
  });
}

function renderSimulationsHub() {
  els.simGrid.innerHTML = state.simulations
    .map(
      (s) => `
      <article class="sim-card">
        <div class="sim-thumb-wrap">
          <img src="${escapeHtml(s.thumbnail)}" alt="${escapeHtml(s.title)} 미리보기" loading="lazy" />
        </div>
        <div class="sim-body">
          <div class="badge-row">
            <span class="source-badge github">${escapeHtml(s.repo)}</span>
            ${(s.tags || []).map((t) => `<span class="tag-chip">${escapeHtml(t)}</span>`).join('')}
          </div>
          <h3>${escapeHtml(s.title)}</h3>
          <p>${escapeHtml(s.description)}</p>
          <div class="sim-actions">
            <button type="button" class="btn btn-primary" data-sim-open="${escapeHtml(s.url)}" data-sim-title="${escapeHtml(s.title)}">
              페이지 내에서 체험
            </button>
            <a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer" class="btn">새 탭 열기</a>
            <a href="${escapeHtml(s.repoUrl)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost">저장소</a>
          </div>
        </div>
      </article>
    `
    )
    .join('');

  els.simGrid.querySelectorAll('[data-sim-open]').forEach((btn) => {
    btn.addEventListener('click', () => {
      openSimModal(btn.dataset.simTitle, btn.dataset.simOpen);
    });
  });
}

function openSimModal(title, url) {
  els.simModalTitle.textContent = title;
  els.simModalExternal.href = url;
  els.simModalIframe.src = url;
  els.simModal.hidden = false;
  document.body.style.overflow = 'hidden';
}

function closeSimModal() {
  els.simModal.hidden = true;
  els.simModalIframe.src = 'about:blank';
  document.body.style.overflow = '';
}

function stepModel(delta) {
  const pool = state.filtered.length ? state.filtered : state.models;
  if (!pool.length) return;
  const idx = pool.findIndex((m) => state.activeModel && m.id === state.activeModel.id);
  const nextIdx = (idx + delta + pool.length) % pool.length;
  selectModel(pool[nextIdx]);
}

function handleLocalFile(file) {
  if (!file) return;
  const ext = '.' + file.name.split('.').pop().toLowerCase();
  if (!['.glb', '.gltf', '.stl', '.obj'].includes(ext)) {
    alert('지원 형식: .glb, .gltf, .stl, .obj');
    return;
  }
  const blobUrl = URL.createObjectURL(file);
  switchView('models');
  selectModel(
    {
      id: `local-${Date.now()}`,
      title: file.name,
      subtitle: '로컬 파일 즉시 미리보기',
      description: '브라우저 메모리에서 직접 로드된 로컬 3D 모델입니다. 서버로 업로드되지 않습니다.',
      source: 'local',
      format: ext.replace('.', '').toUpperCase(),
      modelUrl: blobUrl,
      extHint: file.name,
      isLocal: true,
      tags: ['Local Preview', ext.replace('.', '').toUpperCase()],
      stats: { fileSizeBytes: file.size },
    },
    false
  );
}

function switchView(viewName) {
  els.navTabs.forEach((t) => t.classList.toggle('active', t.dataset.view === viewName));
  els.viewModels.hidden = viewName !== 'models';
  els.viewSims.hidden = viewName !== 'sims';
}

function bindEvents() {
  els.navTabs.forEach((tab) => {
    tab.addEventListener('click', () => switchView(tab.dataset.view));
  });

  els.sourceBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeSource = btn.dataset.source;
      els.sourceBtns.forEach((b) => b.classList.toggle('active', b === btn));
      applyFiltersAndRender();
    });
  });

  els.searchInput.addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    applyFiltersAndRender();
  });

  els.sortSelect.addEventListener('change', (e) => {
    state.sortBy = e.target.value;
    applyFiltersAndRender();
  });

  els.camBtns.forEach((btn) => {
    btn.addEventListener('click', () => setCameraPreset(btn.dataset.cam));
  });

  els.btnPrev.addEventListener('click', () => stepModel(-1));
  els.btnNext.addEventListener('click', () => stepModel(1));
  els.retryBtn.addEventListener('click', () => {
    if (state.activeModel) selectModel(state.activeModel, false);
  });

  els.toggleRotate.addEventListener('click', () => {
    state.autoRotate = !state.autoRotate;
    controls.autoRotate = state.autoRotate;
    els.toggleRotate.classList.toggle('active', state.autoRotate);
  });

  els.toggleWireframe.addEventListener('click', () => {
    state.wireframe = !state.wireframe;
    els.toggleWireframe.classList.toggle('active', state.wireframe);
    if (currentRoot) {
      currentRoot.traverse((obj) => {
        if (obj.isMesh && obj.material) {
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          mats.forEach((m) => {
            m.wireframe = state.wireframe;
          });
        }
      });
    }
  });

  els.toggleGrid.addEventListener('click', () => {
    state.showGrid = !state.showGrid;
    gridHelper.visible = state.showGrid;
    floorRing.visible = state.showGrid;
    els.toggleGrid.classList.toggle('active', state.showGrid);
  });

  els.toggleStudioBg.addEventListener('click', () => {
    state.lightStudio = !state.lightStudio;
    els.viewportShell.classList.toggle('light-studio', state.lightStudio);
    scene.background = new THREE.Color(state.lightStudio ? '#e8eaee' : '#101318');
    els.toggleStudioBg.classList.toggle('active', state.lightStudio);
    els.toggleStudioBg.textContent = state.lightStudio ? '다크 스튜디오' : '라이트 스튜디오';
  });

  els.animToggle.addEventListener('click', () => {
    state.animPlaying = !state.animPlaying;
    els.animToggle.textContent = state.animPlaying ? '❚❚ 일시정지' : '▶ 재생';
    els.animToggle.classList.toggle('active', state.animPlaying);
  });

  els.animSelect.addEventListener('change', (e) => {
    playClip(Number(e.target.value));
  });

  els.btnScreenshot.addEventListener('click', () => {
    renderer.render(scene, camera);
    const link = document.createElement('a');
    link.download = `${state.activeModel?.id || 'model'}-render.png`;
    link.href = renderer.domElement.toDataURL('image/png');
    link.click();
  });

  els.btnFullscreen.addEventListener('click', () => {
    if (!document.fullscreenElement) {
      els.viewportShell.requestFullscreen?.();
    } else {
      document.exitFullscreen?.();
    }
  });

  // Local file picker & drag-and-drop
  els.openLocalBtn.addEventListener('click', () => els.localFileInput.click());
  els.localFileInput.addEventListener('change', (e) => {
    handleLocalFile(e.target.files?.[0]);
    e.target.value = '';
  });

  ['dragenter', 'dragover'].forEach((ev) => {
    els.viewportShell.addEventListener(ev, (e) => {
      e.preventDefault();
      els.viewportShell.classList.add('drag-over');
    });
  });
  ['dragleave', 'drop'].forEach((ev) => {
    els.viewportShell.addEventListener(ev, (e) => {
      e.preventDefault();
      els.viewportShell.classList.remove('drag-over');
    });
  });
  els.viewportShell.addEventListener('drop', (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) handleLocalFile(file);
  });

  // Modal close
  els.simModalClose.addEventListener('click', closeSimModal);
  els.simModal.addEventListener('click', (e) => {
    if (e.target === els.simModal) closeSimModal();
  });

  // Keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    if (e.target.matches('input, textarea, select')) return;
    if (e.key === 'Escape' && !els.simModal.hidden) closeSimModal();
    if (!els.viewModels.hidden) {
      if (e.key === 'ArrowRight') stepModel(1);
      else if (e.key === 'ArrowLeft') stepModel(-1);
      else if (e.key.toLowerCase() === 'r') setCameraPreset('reset');
      else if (e.key.toLowerCase() === 'w') els.toggleWireframe.click();
    }
  });
}

async function bootstrap() {
  initThreeStudio();
  bindEvents();

  try {
    const res = await fetch('./data/models.json', { cache: 'no-cache' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.models = data.models || [];
    state.simulations = data.simulations || [];

    els.navModelsCount.textContent = String(state.models.length);
    els.navSimsCount.textContent = String(state.simulations.length);
    els.metricTotal.textContent = String(state.models.length);
    els.metricGithub.textContent = String(state.models.filter((m) => m.source === 'github').length);
    els.metricDrive.textContent = String(state.models.filter((m) => m.source === 'gdrive').length);

    if (data.generatedAt) {
      const dt = new Date(data.generatedAt);
      els.footerUpdated.textContent = `최근 동기화: ${dt.toLocaleDateString('ko-KR')}`;
    }

    renderCategoryTabs();
    applyFiltersAndRender();
    renderSimulationsHub();

    // Pick initial model from URL hash or prefer a fast local featured model first
    const hashMatch = location.hash.match(/model=([^&]+)/);
    let initial = hashMatch
      ? state.models.find((m) => m.id === decodeURIComponent(hashMatch[1]))
      : null;
    if (!initial) {
      initial =
        state.models.find((m) => m.id === 'hm05-ballista') ||
        state.models.find((m) => m.featured && !m.modelUrl.startsWith('http')) ||
        state.models[0];
    }
    if (initial) {
      selectModel(initial, false);
    }
  } catch (err) {
    showError(`카탈로그(data/models.json)를 불러오지 못했습니다: ${err.message}`);
  }
}

bootstrap();
