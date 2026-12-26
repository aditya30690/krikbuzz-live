// The landing's real-time 3D: a hero cricket ball (side profile -> top-down) and a floodlit
// stadium aerial, both driven by scroll progress p in [0, 1]. Plain three.js, procedural
// assets only. Quality scales down on small/low-power devices; reduced motion snaps.
import * as THREE from 'three'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { whenQuiet } from '../lib/quiet'
import { ballMaps, boardsMap, glowSprite, groundMap, lampPanel, pitchMap, rng } from './textures'

export type Quality = 'high' | 'low'
export type Experience = { setProgress: (p: number) => void; dispose: () => void }

export const STADIUM_FROM = 0.585 // white panels are fully closed around here: swap scenes

const lerp = (a: number, b: number, t: number) => a + (b - a) * t
const clamp01 = (x: number) => Math.min(1, Math.max(0, x))
const seg = (p: number, a: number, b: number) => clamp01((p - a) / (b - a))
const ease = (t: number) => t * t * (3 - 2 * t)
const v3 = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z)
// Hand the main thread back between heavy build steps, and run each step only while the visitor
// is not scrolling or touching: a step can take several hundred ms on a mid-range device.
const breathe = () => whenQuiet(350)

export async function createExperience(
  host: HTMLElement,
  { quality, reduced }: { quality: Quality; reduced: boolean },
): Promise<Experience> {
  await Promise.all([
    document.fonts.load('800 40px "Archivo Variable"'),
    document.fonts.load('600 20px "JetBrains Mono Variable"'),
  ]).catch(() => undefined)
  // A fresh canvas per experience: two renderers must never share one GL context.
  const canvas = document.createElement('canvas')
  canvas.className = 'gl'
  canvas.setAttribute('aria-hidden', 'true')
  host.appendChild(canvas)

  await breathe()
  const high = quality === 'high'
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: high, alpha: true, powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, high ? 1.75 : 1.25))
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.05
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFShadowMap
  // Shadow maps are re-rendered only when a caster moves (the stadium is mostly static).
  renderer.shadowMap.autoUpdate = false
  let stadiumShadows = true

  await breathe()
  const pmrem = new THREE.PMREMGenerator(renderer)
  const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture

  // ------------------------------------------------------------------ ball scene
  const ballScene = new THREE.Scene()
  ballScene.environment = envTex
  ballScene.environmentIntensity = 0.42
  const ballCam = new THREE.PerspectiveCamera(28, 1, 0.1, 100)

  await breathe()
  const maps = ballMaps(high ? 1536 : 1024) // the ball never spans more than ~600 px on screen
  await breathe()
  const leather = new THREE.MeshPhysicalMaterial({
    ...maps,
    bumpScale: 1.8,
    roughness: 1,
    clearcoat: 0.38,
    clearcoatRoughness: 0.42,
  })
  const ball = new THREE.Group()
  const sphere = new THREE.Mesh(new THREE.SphereGeometry(1, high ? 160 : 72, high ? 120 : 54), leather)
  sphere.castShadow = true
  ball.add(sphere)

  // Raised seam: 4 rows of angled thread stitches either side of the groove.
  const PER_ROW = high ? 120 : 84
  const rows = [-0.072, -0.04, 0.04, 0.072]
  const stitchGeo = new THREE.CapsuleGeometry(0.0062, 0.026, 3, 6)
  const stitchMat = new THREE.MeshStandardMaterial({ color: '#efe6d4', roughness: 0.75 })
  const stitches = new THREE.InstancedMesh(stitchGeo, stitchMat, rows.length * PER_ROW)
  stitches.castShadow = high
  const m4 = new THREE.Matrix4()
  const q = new THREE.Quaternion()
  const up = new THREE.Vector3(0, 1, 0)
  let k = 0
  rows.forEach((lat, ri) => {
    for (let i = 0; i < PER_ROW; i++) {
      const th = ((i + (ri % 2) * 0.5) / PER_ROW) * Math.PI * 2
      const pos = new THREE.Vector3(Math.cos(lat) * Math.cos(th), Math.sin(lat), Math.cos(lat) * Math.sin(th)).multiplyScalar(1.001)
      const north = new THREE.Vector3(-Math.sin(lat) * Math.cos(th), Math.cos(lat), -Math.sin(lat) * Math.sin(th))
      const east = new THREE.Vector3(-Math.sin(th), 0, Math.cos(th))
      const dir = north.multiplyScalar(0.55).addScaledVector(east, lat > 0 ? 0.42 : -0.42).normalize()
      q.setFromUnitVectors(up, dir)
      m4.compose(pos, q, new THREE.Vector3(1, 1, 1))
      stitches.setMatrixAt(k++, m4)
    }
  })
  ball.add(stitches)
  // Seam plane vertical and slightly turned: the classic "seam-up" profile.
  const ballPivot = new THREE.Group()
  ballPivot.add(ball)
  ballPivot.rotation.set(0.1, 0.5, Math.PI / 2 - 0.25)
  const ballRoot = new THREE.Group()
  ballRoot.add(ballPivot)
  ballScene.add(ballRoot)

  const key = new THREE.DirectionalLight('#fff3e6', 2.6)
  key.position.set(-3, 5, 4)
  key.castShadow = true
  key.shadow.mapSize.set(high ? 2048 : 1024, high ? 2048 : 1024)
  key.shadow.radius = 6
  Object.assign(key.shadow.camera, { left: -3, right: 3, top: 3, bottom: -3, near: 0.5, far: 20 })
  key.shadow.bias = -0.0005
  const rim = new THREE.DirectionalLight('#9fc4ff', 2.2)
  rim.position.set(4, 1.5, -4)
  const fill = new THREE.HemisphereLight('#ffffff', '#b8a898', 0.5)
  ballScene.add(key, rim, fill)

  const catcher = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), new THREE.ShadowMaterial({ opacity: 0.2 }))
  catcher.rotation.x = -Math.PI / 2
  catcher.position.y = -1.02
  catcher.receiveShadow = true
  ballRoot.add(catcher)

  // Floating motes for depth.
  const sprite = glowSprite()
  const moteGeo = new THREE.BufferGeometry()
  const motes = new Float32Array(240 * 3)
  const r0 = rng(4)
  for (let i = 0; i < motes.length; i += 3) {
    motes[i] = (r0() - 0.5) * 12
    motes[i + 1] = (r0() - 0.5) * 7
    motes[i + 2] = (r0() - 0.5) * 6 - 1
  }
  moteGeo.setAttribute('position', new THREE.BufferAttribute(motes, 3))
  const moteMat = new THREE.PointsMaterial({ size: 0.035, map: sprite, transparent: true, depthWrite: false, color: '#b9a99a', opacity: 0.6 })
  const moteCloud = new THREE.Points(moteGeo, moteMat)
  ballScene.add(moteCloud)

  await breathe()
  // ------------------------------------------------------------------ stadium scene
  const stadium = new THREE.Scene()
  stadium.fog = new THREE.FogExp2('#070a14', 0.00055)
  const stadiumCam = new THREE.PerspectiveCamera(42, 1, 1, 2500)
  const R = 72 // outfield radius (m)

  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(1400, 32, 16),
    new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      fog: false,
      uniforms: {},
      vertexShader: 'varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader:
        'varying vec3 vP; void main(){ float h = clamp(vP.y,0.0,1.0); vec3 zen = vec3(0.012,0.02,0.045); vec3 hor = vec3(0.05,0.065,0.11); vec3 glow = vec3(0.22,0.14,0.09); vec3 c = mix(hor, zen, pow(h,0.45)); c += glow * pow(1.0-h, 10.0) * 0.6; gl_FragColor = vec4(c,1.0); }',
    }),
  )
  stadium.add(sky)
  const starGeo = new THREE.BufferGeometry()
  const stars = new Float32Array(900 * 3)
  const r1 = rng(9)
  for (let i = 0; i < stars.length; i += 3) {
    const a = r1() * Math.PI * 2
    const e = 0.15 + r1() * 1.3
    stars[i] = Math.cos(a) * Math.cos(e) * 1200
    stars[i + 1] = Math.sin(e) * 1200
    stars[i + 2] = Math.sin(a) * Math.cos(e) * 1200
  }
  starGeo.setAttribute('position', new THREE.BufferAttribute(stars, 3))
  stadium.add(new THREE.Points(starGeo, new THREE.PointsMaterial({ size: 2.2, color: '#c9d4ff', fog: false, transparent: true, opacity: 0.7, map: sprite, depthWrite: false })))

  // Dark surroundings (car parks, city) so the bowl sits in the night, not in the sky.
  const land = new THREE.Mesh(new THREE.CircleGeometry(900, 48), new THREE.MeshStandardMaterial({ color: '#0c0e12', roughness: 1 }))
  land.rotation.x = -Math.PI / 2
  land.position.y = -0.4
  stadium.add(land)
  await breathe()
  const ground = new THREE.Mesh(
    new THREE.CircleGeometry(R + 6, 128),
    new THREE.MeshStandardMaterial({ map: groundMap(high ? 2048 : 1024, R + 6), roughness: 0.92 }),
  )
  ground.rotation.x = -Math.PI / 2
  ground.receiveShadow = true
  stadium.add(ground)

  const pitch = new THREE.Mesh(new THREE.PlaneGeometry(3.05, 20.12), new THREE.MeshStandardMaterial({ map: pitchMap(), roughness: 0.95 }))
  pitch.rotation.x = -Math.PI / 2
  pitch.position.y = 0.02
  pitch.receiveShadow = true
  stadium.add(pitch)
  // Stumps and bails at both ends; the striker's set (z < 0) is the one the delivery hits.
  const stumpMat = new THREE.MeshPhysicalMaterial({ color: '#f4efe2', roughness: 0.42, clearcoat: 0.5, clearcoatRoughness: 0.35 })
  const stumpGeo = new THREE.CylinderGeometry(0.018, 0.018, 0.71, 14)
  stumpGeo.translate(0, 0.355, 0)
  const bailGeo = new THREE.CylinderGeometry(0.008, 0.008, 0.11, 8)
  bailGeo.rotateZ(Math.PI / 2)
  const strikerStumps: THREE.Mesh[] = []
  const bails: { m: THREE.Mesh; home: THREE.Vector3; vel: THREE.Vector3; spin: THREE.Vector3 }[] = []
  for (const z of [-10.06, 10.06]) {
    for (const x of [-0.11, 0, 0.11]) {
      const st = new THREE.Mesh(stumpGeo, stumpMat)
      st.position.set(x, 0, z)
      st.castShadow = high
      stadium.add(st)
      if (z < 0) strikerStumps.push(st)
    }
    for (const [i, x] of [-0.055, 0.055].entries()) {
      const b = new THREE.Mesh(bailGeo, stumpMat)
      b.position.set(x, 0.722, z)
      stadium.add(b)
      if (z < 0) bails.push({ m: b, home: b.position.clone(), vel: v3(i ? 1.1 : -0.9, 3.4 + i * 0.5, -1.8 - i * 0.6), spin: v3(7 + i * 3, 4 - i * 9, 11) })
    }
  }
  // The striker's bat: willow blade with a darker edge and a rubber grip.
  const batGroup = new THREE.Group()
  const blade = new THREE.Mesh(new THREE.BoxGeometry(0.108, 0.56, 0.045), new THREE.MeshStandardMaterial({ color: '#c58c46', roughness: 0.5 }))
  const handle = new THREE.Mesh(new THREE.CylinderGeometry(0.017, 0.017, 0.3, 10), new THREE.MeshStandardMaterial({ color: '#b02a2a', roughness: 0.9 }))
  handle.position.y = 0.43
  batGroup.add(blade, handle)
  // Dropped on the crease after the batter is beaten.
  batGroup.position.set(0.62, 0.024, -8.75)
  batGroup.rotation.set(-Math.PI / 2, 0, 0.75)
  blade.castShadow = handle.castShadow = high
  stadium.add(batGroup)
  // The delivery: a red ball scrubbed down the pitch by scroll, with a short glowing trail.
  const delivery = new THREE.Mesh(new THREE.SphereGeometry(0.036, 24, 16), new THREE.MeshStandardMaterial({ color: '#a3161c', roughness: 0.35 }))
  delivery.castShadow = high
  delivery.visible = false
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: sprite, color: '#ffb27a', transparent: true, opacity: 0.8, depthWrite: false, blending: THREE.AdditiveBlending }))
  halo.scale.setScalar(0.45)
  delivery.add(halo)
  stadium.add(delivery)
  const TRAIL = 14
  const trailPos = new Float32Array(TRAIL * 3)
  const trailGeo = new THREE.BufferGeometry()
  trailGeo.setAttribute('position', new THREE.BufferAttribute(trailPos, 3))
  const trail = new THREE.Points(trailGeo, new THREE.PointsMaterial({ size: 0.16, color: '#ffc58f', transparent: true, opacity: 0.7, depthWrite: false, blending: THREE.AdditiveBlending, map: sprite }))
  trail.visible = false
  stadium.add(trail)
  const RELEASE = v3(0.28, 2.15, 8.7)
  const BOUNCE = v3(0.06, 0.036, -3.6)
  const HIT = v3(0.02, 0.5, -10.04)
  const ballAt = (u: number, out: THREE.Vector3) => {
    if (u < 0.62) {
      const k = u / 0.62
      return out.set(lerp(RELEASE.x, BOUNCE.x, k), lerp(RELEASE.y, BOUNCE.y, k) + Math.sin(k * Math.PI) * 0.35, lerp(RELEASE.z, BOUNCE.z, k))
    }
    const k = (u - 0.62) / 0.38
    return out.set(lerp(BOUNCE.x, HIT.x, k), lerp(BOUNCE.y, HIT.y, k) + Math.sin(k * Math.PI) * 0.12, lerp(BOUNCE.z, HIT.z, k))
  }
  const tmpV = new THREE.Vector3()

  const rope = new THREE.Mesh(new THREE.TorusGeometry(R, 0.18, 6, 180), new THREE.MeshStandardMaterial({ color: '#f5f5f5', roughness: 0.6 }))
  rope.rotation.x = Math.PI / 2
  rope.position.y = 0.15
  stadium.add(rope)
  const boardsTex = boardsMap()
  boardsTex.wrapS = THREE.RepeatWrapping
  boardsTex.repeat.set(-3, 1) // seen from inside the ring: mirror so the words read correctly
  const boards = new THREE.Mesh(
    new THREE.CylinderGeometry(R + 4, R + 4, 1.1, 180, 1, true),
    new THREE.MeshBasicMaterial({ map: boardsTex, side: THREE.DoubleSide, toneMapped: false }),
  )
  boards.position.y = 0.55
  stadium.add(boards)

  // Stands: two sloped tiers and a roof ring.
  const profile = [
    [R + 5.5, 0], [R + 6, 1.4], [R + 26, 13], [R + 27, 13.2], [R + 27.5, 16], [R + 46, 29], [R + 47, 31], [R + 47, 0],
  ].map(([x, y]) => new THREE.Vector2(x, y))
  const standMat = new THREE.MeshStandardMaterial({ color: '#2a2c33', roughness: 0.85, side: THREE.DoubleSide })
  const stands = new THREE.Mesh(new THREE.LatheGeometry(profile, 160), standMat)
  stands.receiveShadow = high
  stadium.add(stands)
  const roof = new THREE.Mesh(
    new THREE.LatheGeometry([new THREE.Vector2(R + 49, 36), new THREE.Vector2(R + 40, 35), new THREE.Vector2(R + 39.5, 34.2), new THREE.Vector2(R + 49, 34.6)], 160),
    new THREE.MeshStandardMaterial({ color: '#1b1d22', roughness: 0.6, metalness: 0.4, side: THREE.DoubleSide }),
  )
  stadium.add(roof)
  // Colour-cycling LED ring under the roof edge: dynamic but restrained.
  const ledUniforms = { uTime: { value: 0 } }
  const led = new THREE.Mesh(
    new THREE.TorusGeometry(R + 39.7, 0.35, 6, 240),
    new THREE.ShaderMaterial({
      uniforms: ledUniforms,
      toneMapped: false,
      vertexShader: 'varying vec3 vP; void main(){ vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader:
        'uniform float uTime; varying vec3 vP; vec3 hsv(float h){ vec3 k = clamp(abs(mod(h*6.0+vec3(0.0,4.0,2.0),6.0)-3.0)-1.0,0.0,1.0); return k; } void main(){ float a = atan(vP.y, vP.x); vec3 c = hsv(fract(a/6.2831*2.0 + uTime*0.03)); gl_FragColor = vec4(mix(vec3(1.0), c, 0.7)*1.6, 1.0); }',
    }),
  )
  led.rotation.x = Math.PI / 2
  led.position.y = 34.4
  stadium.add(led)

  // Crowd: instanced fans on the tiers, colourful supporter blocks by sector.
  // Realistic crowd: supporter blocks in the two teams' colours with muted neutrals between,
  // instead of rainbow sectors.
  const home = ['#139c90', '#1fb5a6', '#0d6f67'].map((c) => new THREE.Color(c))
  const away = ['#e08a17', '#f29a1f', '#b86a0e'].map((c) => new THREE.Color(c))
  const neutral = ['#e9e6df', '#2b3446', '#4a4f5a', '#1a1d24', '#8c8f96', '#3b5aa8', '#a3262c'].map((c) => new THREE.Color(c))
  const fanGeo = new THREE.BoxGeometry(0.44, 0.95, 0.4)
  const fanMat = new THREE.MeshStandardMaterial({ roughness: 0.9 })
  const maxFans = high ? 17000 : 6000
  const crowd = new THREE.InstancedMesh(fanGeo, fanMat, maxFans)
  const r2 = rng(13)
  const tiers = [
    { r0: R + 7, r1: R + 25.5, h0: 1.4, h1: 13 },
    { r0: R + 28.5, r1: R + 45.5, h0: 16, h1: 29 },
  ]
  const ringsTotal = 34
  const density = maxFans / 26000
  let n = 0
  const tmp = new THREE.Object3D()
  const col = new THREE.Color()
  for (const t of tiers) {
    const rowsN = ringsTotal / 2
    for (let row = 0; row < rowsN && n < maxFans; row++) {
      const rr = lerp(t.r0, t.r1, row / (rowsN - 1))
      const hh = lerp(t.h0, t.h1, row / (rowsN - 1))
      const seats = Math.floor((Math.PI * 2 * rr) / 0.8)
      for (let s = 0; s < seats && n < maxFans; s++) {
        if (r2() > density) continue
        const a = (s / seats) * Math.PI * 2
        tmp.position.set(Math.cos(a) * rr, hh + 0.5, Math.sin(a) * rr)
        tmp.rotation.set(0, -a + Math.PI / 2, 0)
        tmp.scale.set(0.8 + r2() * 0.35, 0.82 + r2() * 0.36, 1)
        tmp.updateMatrix()
        crowd.setMatrixAt(n, tmp.matrix)
        const sector = Math.floor(((a + 0.2) / (Math.PI * 2)) * 10) % 5 // 0-1 home, 2-3 away, 4 mixed
        const pick = (l: THREE.Color[]) => l[Math.floor(r2() * l.length)]
        const u = r2()
        col.copy(sector < 2 ? (u < 0.7 ? pick(home) : pick(neutral)) : sector < 4 ? (u < 0.7 ? pick(away) : pick(neutral)) : u < 0.25 ? pick(home) : u < 0.5 ? pick(away) : pick(neutral))
        col.multiplyScalar(0.3 + r2() * 0.32)
        crowd.setColorAt(n, col)
        n++
      }
    }
  }
  crowd.count = n
  stadium.add(crowd)

  // Camera flashes twinkling in the stands.
  const flashGeo = new THREE.BufferGeometry()
  const flashN = high ? 420 : 160
  const fp = new Float32Array(flashN * 3)
  const fs = new Float32Array(flashN)
  for (let i = 0; i < flashN; i++) {
    const t = tiers[i % 2]
    const u = r2()
    const a = r2() * Math.PI * 2
    const rr = lerp(t.r0, t.r1, u)
    fp.set([Math.cos(a) * rr, lerp(t.h0, t.h1, u) + 1.2, Math.sin(a) * rr], i * 3)
    fs[i] = r2() * 100
  }
  flashGeo.setAttribute('position', new THREE.BufferAttribute(fp, 3))
  flashGeo.setAttribute('seed', new THREE.BufferAttribute(fs, 1))
  const flashUniforms = { uTime: { value: 0 }, uMap: { value: sprite }, uScale: { value: 1 } }
  stadium.add(
    new THREE.Points(
      flashGeo,
      new THREE.ShaderMaterial({
        uniforms: flashUniforms,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        vertexShader:
          'attribute float seed; uniform float uTime; uniform float uScale; varying float vA; void main(){ float t = fract(uTime*0.35 + seed); vA = smoothstep(0.0,0.02,t) * (1.0 - smoothstep(0.02,0.09,t)); vec4 mv = modelViewMatrix * vec4(position,1.0); gl_PointSize = uScale * 900.0 / -mv.z; gl_Position = projectionMatrix * mv; }',
        fragmentShader: 'uniform sampler2D uMap; varying float vA; void main(){ vec4 t = texture2D(uMap, gl_PointCoord); gl_FragColor = vec4(vec3(1.0,0.97,0.9), t.a * vA); }',
      }),
    ),
  )

  // Floodlight towers with lamp heads, spotlights and soft volumetric cones.
  const lampTex = lampPanel()
  const towerMat = new THREE.MeshStandardMaterial({ color: '#3a3d44', roughness: 0.5, metalness: 0.6 })
  const coneMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
    vertexShader:
      'varying float vY; varying vec3 vN; varying vec3 vV; void main(){ vY = uv.y; vN = normalize(normalMatrix*normal); vec4 mv = modelViewMatrix*vec4(position,1.0); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }',
    fragmentShader:
      'varying float vY; varying vec3 vN; varying vec3 vV; void main(){ float edge = pow(abs(dot(vN, vV)), 1.6); float a = 0.075 * pow(vY, 1.4) * edge; gl_FragColor = vec4(1.0,0.93,0.8, a); }',
  })
  const towers = 6
  const spots: THREE.SpotLight[] = []
  for (let i = 0; i < towers; i++) {
    const a = (i / towers) * Math.PI * 2 + Math.PI / 6
    const tr = R + 52
    const H = 62
    const tower = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 1.5, H, 8), towerMat)
    tower.position.set(Math.cos(a) * tr, H / 2, Math.sin(a) * tr)
    stadium.add(tower)
    const head = new THREE.Group()
    head.position.set(Math.cos(a) * tr, H + 3, Math.sin(a) * tr)
    head.lookAt(0, 0, 0)
    const back = new THREE.Mesh(new THREE.BoxGeometry(13, 8, 0.8), towerMat)
    const face = new THREE.Mesh(new THREE.PlaneGeometry(12.4, 7.6), new THREE.MeshBasicMaterial({ map: lampTex, toneMapped: false }))
    face.position.z = 0.45
    face.material.color.setScalar(2.2)
    head.add(back, face)
    stadium.add(head)
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: sprite, color: '#fff1da', transparent: true, opacity: 0.85, depthWrite: false, blending: THREE.AdditiveBlending, fog: false }))
    glow.scale.setScalar(55)
    glow.position.copy(head.position)
    stadium.add(glow)
    const spot = new THREE.SpotLight('#fff4e2', 4.2, 0, 0.5, 0.55, 0)
    spot.position.copy(head.position)
    spot.target.position.set(-Math.cos(a) * 18, 0, -Math.sin(a) * 18)
    if (high && i % 3 === 0) {
      spot.castShadow = true
      spot.shadow.mapSize.set(1024, 1024)
      spot.shadow.bias = -0.0004
    }
    stadium.add(spot, spot.target)
    spots.push(spot)
    // Cone from the head towards the middle.
    const len = head.position.length() * 1.05
    const cone = new THREE.Mesh(new THREE.ConeGeometry(34, len, 40, 1, true), coneMat)
    cone.geometry.translate(0, -len / 2, 0) // apex at the lamp
    cone.position.copy(head.position)
    cone.lookAt(0, -20, 0)
    cone.rotateX(-Math.PI / 2)
    stadium.add(cone)
  }
  stadium.add(new THREE.HemisphereLight('#3b4a78', '#050a05', 0.12))

  // Players: fielding side in teal, batters in saffron, umpires in black.
  const kit = (c: string) => new THREE.MeshStandardMaterial({ color: c, roughness: 0.7 })
  const bodyGeo = new THREE.CapsuleGeometry(0.3, 1.15, 4, 8)
  const headGeo = new THREE.SphereGeometry(0.17, 10, 8)
  const players = new THREE.Group()
  stadium.add(players)
  const person = (x: number, z: number, m: THREE.Material) => {
    const g = new THREE.Group()
    const b = new THREE.Mesh(bodyGeo, m)
    b.position.y = 0.88
    const h = new THREE.Mesh(headGeo, kit('#3b2a20'))
    h.position.y = 1.85
    b.castShadow = h.castShadow = high
    g.add(b, h)
    g.position.set(x, 0, z)
    players.add(g)
  }
  const field = kit('#13a194')
  ;[[0, -12.5], [1.6, -13.2], [3.4, -12.6], [6.5, -10], [24, -4], [22, 9], [10, 28], [-11, 27], [-26, 3], [-22, -44], [30, -48], [0.4, 13.2]].forEach(([x, z]) => person(x, z, field))
  const bat = kit('#f29a1f')
  person(0.3, -9.2, bat)
  person(-0.9, 10.6, bat)
  person(-1.2, 12.6, kit('#16171a'))
  person(14, -9.5, kit('#16171a'))

  // Dust drifting through the floodlight beams.
  const dustN = high ? 900 : 300
  const dust = new Float32Array(dustN * 3)
  for (let i = 0; i < dustN; i++) dust.set([(r2() - 0.5) * 160, 5 + r2() * 55, (r2() - 0.5) * 160], i * 3)
  const dustGeo = new THREE.BufferGeometry()
  dustGeo.setAttribute('position', new THREE.BufferAttribute(dust, 3))
  const dustCloud = new THREE.Points(dustGeo, new THREE.PointsMaterial({ size: 0.9, map: sprite, color: '#fff3dc', transparent: true, opacity: 0.35, depthWrite: false, blending: THREE.AdditiveBlending }))
  stadium.add(dustCloud)

  // ------------------------------------------------------------------ loop
  let target = 0
  let p = 0
  let raf = 0
  let width = 0
  let height = 0
  const timer = new THREE.Timer()
  // Adaptive resolution: drop pixel ratio when frames run long, recover when there is headroom.
  const maxDpr = Math.min(window.devicePixelRatio, high ? 1.75 : 1.25)
  let dpr = maxDpr
  let acc = 0
  let frames = 0
  let paused = false
  let slow = 0
  let fast = 0
  let disposed = false
  const camPos = new THREE.Vector3()
  const camLook = new THREE.Vector3()
  const BROADCAST = { pos: v3(0.9, 7.5, 52), look: v3(0, 0.4, -6), fov: 13 }
  const CLOSE = { pos: v3(1.15, 0.75, -6.4), look: v3(0, 0.4, -10.06), fov: 34 }

  const resize = () => {
    const w = canvas.clientWidth
    const h = canvas.clientHeight
    if (w === width && h === height) return
    width = w
    height = h
    renderer.setSize(w, h, false)
    for (const cam of [ballCam, stadiumCam]) {
      cam.aspect = w / h
      cam.updateProjectionMatrix()
    }
  }

  const frame = (now?: number) => {
    raf = 0
    if (paused) return
    raf = requestAnimationFrame(frame)
    resize()
    timer.update(now)
    const raw = timer.getDelta()
    const dt = Math.min(raw, 0.05)
    if (raw < 0.25) {
      acc += raw
      frames++
    }
    if (acc > 1.5) {
      const avg = acc / frames
      // Hysteresis: drop after 2 slow windows, raise after 4 fast ones (no resize ping-pong).
      slow = avg > 0.022 ? slow + 1 : 0
      fast = avg < 0.0125 ? fast + 1 : 0
      const next = slow >= 2 ? Math.max(0.75, dpr - 0.25) : fast >= 4 ? Math.min(maxDpr, dpr + 0.25) : dpr
      if (next !== dpr) slow = fast = 0
      if (next !== dpr) {
        dpr = next
        renderer.setPixelRatio(dpr)
        width = 0 // force the drawing buffer to the new size
        resize()
      }
      acc = frames = 0
    }
    const t = timer.getElapsed()
    p = reduced ? target : p + (target - p) * (1 - Math.exp(-dt * 20)) // ~50 ms: follows the wheel, no lag
    const mobile = width < 720

    if (p < STADIUM_FROM) {
      // Side profile -> lifted above the dark panel -> top-down between closing panels.
      const lift = ease(seg(p, 0.1, 0.3))
      const top = ease(seg(p, 0.42, 0.56))
      const el = top * (Math.PI / 2 - 0.02)
      // Phones in portrait: size and place the ball in the band above the headline
      // (radius <= 37% of width and 16.5% of height, top edge below the section label).
      const portrait = mobile && height > width
      const tanHalf = Math.tan(THREE.MathUtils.degToRad(ballCam.fov / 2))
      const rPx = Math.min(0.37 * width, 0.165 * height)
      const fitDist = portrait ? height / 2 / (rPx * tanHalf) : mobile ? 9.2 : 7.6
      const fitY = portrait ? (1 - (2 * (112 + rPx)) / height) * fitDist * tanHalf : 0.85
      const dist = lerp(fitDist, 7.8, top)
      ballCam.position.set(0, Math.sin(el) * dist, Math.cos(el) * dist)
      ballCam.lookAt(0, 0, 0)
      const x = mobile ? 0 : lerp(lerp(1.85, 1.35, lift), 0, top)
      const y = mobile ? lerp(lerp(fitY, fitY + 0.3, lift), 0, top) : lerp(lerp(-0.05, 0.75, lift), 0, top)
      ballRoot.position.set(x, y * (1 - top), 0)
      catcher.visible = top < 0.98
      if (!reduced) {
        ball.rotation.y = t * 0.35 + p * 14 // seam-up spin, scrubbed by scroll
        ballPivot.rotation.x = 0.1 + Math.sin(t * 0.6) * 0.04
        moteCloud.rotation.y = t * 0.02
      }
      renderer.toneMappingExposure = 1.05
      renderer.shadowMap.needsUpdate = true // the ball spins every frame
      stadiumShadows = true
      renderer.render(ballScene, ballCam)
    } else {
      // Aerial top-down that slowly turns and descends into a broadcast angle, then cuts
      // behind the bowler's arm: the delivery beats the bat and takes the stumps.
      const s = ease(seg(p, STADIUM_FROM, 0.8))
      const a = s * 0.9 + (reduced ? 0 : t * 0.015)
      const d = lerp(4, mobile ? 112 : 108, s) // stays inside the floodlight ring (towers at R + 52)
      const h = lerp(mobile ? 330 : 255, mobile ? 46 : 34, s)
      camPos.set(Math.sin(a) * d, h, Math.cos(a) * d)
      camLook.set(0, lerp(0, 10, s), 0)
      let fov = mobile ? 50 : 42
      const toBroadcast = ease(seg(p, 0.79, 0.84))
      const toClose = ease(seg(p, 0.885, 0.925))
      if (toBroadcast > 0) {
        const bf = mobile ? BROADCAST.fov * 1.9 : BROADCAST.fov
        camPos.lerp(BROADCAST.pos, toBroadcast)
        camLook.lerp(BROADCAST.look, toBroadcast)
        fov = lerp(fov, bf, toBroadcast)
        if (toClose > 0) {
          camPos.lerp(CLOSE.pos, toClose)
          camLook.lerp(CLOSE.look, toClose)
          fov = lerp(bf, mobile ? CLOSE.fov * 1.35 : CLOSE.fov, toClose)
        }
      }
      players.visible = toBroadcast < 0.35 // clear the line of sight down the pitch
      stadiumCam.position.copy(camPos)
      stadiumCam.lookAt(camLook)
      if (stadiumCam.fov !== fov) {
        stadiumCam.fov = fov
        stadiumCam.updateProjectionMatrix()
      }
      // Delivery (u) and the bails flying after impact (k).
      const u = seg(p, 0.835, 0.885)
      delivery.visible = trail.visible = u > 0 && u < 1
      if (delivery.visible) {
        ballAt(u, delivery.position)
        for (let i = 0; i < TRAIL; i++) {
          ballAt(Math.max(0, u - i * 0.012), tmpV)
          trailPos.set([tmpV.x, tmpV.y, tmpV.z], i * 3)
        }
        trailGeo.attributes.position.needsUpdate = true
      }
      const k = seg(p, 0.885, 0.93) * 0.55
      for (const b of bails) {
        b.m.position.set(b.home.x + b.vel.x * k, Math.max(0.01, b.home.y + b.vel.y * k - 4.9 * k * k), b.home.z + b.vel.z * k)
        b.m.rotation.set(b.spin.x * k, b.spin.y * k, b.spin.z * k)
      }
      const knock = ease(seg(p, 0.885, 0.9))
      strikerStumps[1].rotation.x = -0.32 * knock
      strikerStumps[0].rotation.set(-0.12 * knock, 0, 0.1 * knock)
      strikerStumps[2].rotation.set(-0.16 * knock, 0, -0.12 * knock)
      if (!reduced) {
        ledUniforms.uTime.value = t
        flashUniforms.uTime.value = t
        dustCloud.rotation.y = t * 0.01
        boardsTex.offset.x = (t * 0.01) % 1
      }
      flashUniforms.uScale.value = renderer.getPixelRatio()
      renderer.toneMappingExposure = 0.95
      const moving = (u > 0 && u < 1) || (k > 0 && k < 0.55) || (knock > 0 && knock < 1)
      if (moving || stadiumShadows) renderer.shadowMap.needsUpdate = true
      stadiumShadows = moving
      renderer.render(stadium, stadiumCam)
    }
  }
  // Parallel shader compile (where supported) instead of a blocking compile on frame one.
  await renderer.compileAsync(ballScene, ballCam).catch(() => undefined)
  await breathe()
  frame()
  // Compile the stadium's shaders off the critical path, so the scene swap never hitches.
  // compileAsync skips invisible objects: show the delivery parts while compiling.
  delivery.visible = trail.visible = true
  const warm = renderer.compileAsync(stadium, stadiumCam).catch(() => undefined)
  delivery.visible = trail.visible = false
  // Texture uploads and remaining GPU set-up happen on an object's first real render. Do that
  // once, hidden, while the reader is still on the hero: render the stadium at the aerial and
  // close-up poses, then redraw the ball scene in the same task so only the ball is presented.
  const warmUp = () => {
    if (disposed || p >= STADIUM_FROM - 0.05) return
    const pos = stadiumCam.position.clone()
    const fov0 = stadiumCam.fov
    delivery.visible = trail.visible = true
    for (const [cp, look, fov] of [[v3(0, 330, 4), v3(0, 0, 0), 42], [CLOSE.pos, CLOSE.look, CLOSE.fov]] as const) {
      stadiumCam.position.copy(cp)
      stadiumCam.lookAt(look)
      stadiumCam.fov = fov
      stadiumCam.updateProjectionMatrix()
      renderer.shadowMap.needsUpdate = true
      renderer.render(stadium, stadiumCam)
    }
    delivery.visible = trail.visible = false
    stadiumCam.position.copy(pos)
    stadiumCam.fov = fov0
    stadiumCam.updateProjectionMatrix()
    renderer.shadowMap.needsUpdate = true
    renderer.render(ballScene, ballCam)
  }
  const idle = (fn: () => void) => (typeof requestIdleCallback === 'function' ? requestIdleCallback(fn, { timeout: 2500 }) : setTimeout(fn, 1200))
  warm.then(() => whenQuiet(600)).then(() => idle(warmUp))
  void warm
  const setPaused = (v: boolean) => {
    if (v === paused) return
    paused = v
    if (!v && !raf) {
      timer.reset()
      raf = requestAnimationFrame(frame)
    }
  }
  let inView = true
  const io = new IntersectionObserver(([e]) => {
    inView = e.isIntersecting
    setPaused(!inView || document.hidden)
  })
  io.observe(host)
  const onVis = () => setPaused(!inView || document.hidden)
  document.addEventListener('visibilitychange', onVis)

  return {
    setProgress: (v) => {
      target = clamp01(v)
    },
    dispose: () => {
      cancelAnimationFrame(raf)
      paused = true
      disposed = true
      io.disconnect()
      document.removeEventListener('visibilitychange', onVis)
      for (const sc of [ballScene, stadium])
        sc.traverse((o) => {
          const m = o as THREE.Mesh
          m.geometry?.dispose()
          const mat = m.material as THREE.Material | THREE.Material[] | undefined
          for (const x of Array.isArray(mat) ? mat : mat ? [mat] : []) {
            for (const v of Object.values(x)) if (v instanceof THREE.Texture) v.dispose()
            x.dispose()
          }
        })
      envTex.dispose()
      pmrem.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
    },
  }
}

export function webglAvailable() {
  try {
    const c = document.createElement('canvas')
    return !!(c.getContext('webgl2') || c.getContext('webgl'))
  } catch {
    return false
  }
}
