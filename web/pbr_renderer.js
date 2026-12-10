// SatDesign Studio V1.0 - Zero-Dependency Native WebGL Real-Time PBR Spacecraft Renderer
// Generates procedural aerospace textures (Gold Kapton MLI, GaAs Solar Cells, OSR Radiator Tiles,
// Brushed Aluminum, PICA Carbon Ablator, Coated Optical Glass) & renders with sunlight + Earthshine!

(function () {
  "use strict";

  const SKY_VS = `
    attribute vec2 aPos;
    varying vec2 vUv;
    void main() {
      vUv = aPos * 0.5 + 0.5;
      gl_Position = vec4(aPos, 0.999, 1.0);
    }
  `;

  const SKY_FS = `
    precision highp float;
    varying vec2 vUv;
    uniform vec2 uCam;
    uniform float uAspect;
    uniform float uFovTan;
    uniform vec3 uCamFwd;
    uniform vec3 uCamRight;
    uniform vec3 uCamUp;
    uniform sampler2D uEarthTex;
    uniform sampler2D uCloudTex;
    uniform sampler2D uNightTex;
    uniform sampler2D uSpecTex;
    uniform float uEarthReady;
    uniform float uCloudsReady;
    uniform float uNightReady;

    float hash(vec2 p) {
      return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
    }

    vec3 acesFilm(vec3 x) {
      return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
    }

    // Rotate surface normal so sunlit nadir (+Z) showcases real East Asia / Japan / Pacific (~30N, 120E)
    vec2 normalToEarthUv(vec3 n) {
      // Tilt 60 deg around X so +30 deg N sits directly below spacecraft
      float ct = 0.500, st = 0.8660254;
      vec3 r = vec3(n.x, n.y * ct - n.z * st, n.y * st + n.z * ct);
      float lon = atan(r.y, r.x) + 3.665; // ~120 deg E (East China Sea, Taiwan, Japan, Western Pacific)
      float lat = asin(clamp(r.z, -1.0, 1.0));
      float u = lon / 6.28318530718 + 0.5;
      float v = clamp(0.5 - lat / 3.14159265359, 0.001, 0.999);
      return vec2(u, v);
    }

    void main() {
      vec2 ndc = vUv * 2.0 - 1.0;
      vec3 rd = normalize(uCamFwd + ndc.x * uAspect * uFovTan * uCamRight + ndc.y * uFovTan * uCamUp);

      // Deep space obsidian void (linear)
      vec3 col = vec3(0.0025, 0.0032, 0.0052);

      // Crisp 3D-direction procedural starfield (locked to celestial sphere as camera orbits)
      float sLon = atan(rd.y, rd.x);
      float sLat = asin(clamp(rd.z, -1.0, 1.0));
      for (int layer = 0; layer < 2; layer++) {
        float sc = layer == 0 ? 165.0 : 285.0;
        vec2 sp = vec2(sLon * 0.65, sLat) * sc;
        vec2 ip = floor(sp);
        vec2 fp = fract(sp) - 0.5;
        float r = hash(ip + float(layer) * 41.0);
        if (r > 0.975) {
          float d = length(fp);
          float star = smoothstep(0.24, 0.015, d) * ((r - 0.975) / 0.025);
          vec3 tint = r > 0.993 ? vec3(0.70, 0.86, 1.0) : (r > 0.985 ? vec3(1.0, 0.93, 0.80) : vec3(0.92, 0.95, 1.0));
          col += tint * star * star * (layer == 0 ? 0.65 : 0.35);
        }
      }

      // True 3D Ray-Traced 8K Earth Sphere positioned at nadir (-Z) beneath the orbiting satellite
      // R_e = 6.371 (1000 km units), orbital vantage = (0, 0, -7.50) -> sweeping curved orbital horizon with >1:1 native 8K detail!
      vec3 eCenter = vec3(0.0, 0.0, -7.50);
      float R_e = 6.371;
      vec3 oc = -eCenter;
      float b = dot(oc, rd);
      float c = dot(oc, oc) - R_e * R_e;
      float disc = b * b - c;

      // Oblique cinematic raking sunlight for dramatic continent relief + twilight terminator + city lights
      vec3 Lsun = normalize(vec3(0.76, -0.52, 0.38));

      if (disc > 0.0 && (-b - sqrt(disc)) > 0.0) {
        float t = -b - sqrt(disc);
        vec3 hitP = rd * t;
        vec3 N = normalize(hitP - eCenter);
        float NdotL = dot(N, Lsun);
        float NdotV = max(dot(N, -rd), 0.0);
        float sunLit = smoothstep(-0.08, 0.22, NdotL);
        float dayDiff = max(NdotL, 0.0);
        float nightMask = smoothstep(0.08, -0.18, NdotL);

        vec2 eUv = normalToEarthUv(N);
        vec3 albedo = vec3(0.015, 0.055, 0.16);
        float cloudVal = 0.0;
        float cloudShadow = 0.0;
        float oceanMask = 0.6;
        vec3 nightCol = vec3(0.0);

        if (uEarthReady > 0.5) {
          // Decode sRGB 8K NASA Blue Marble to true linear light for crisp contrast and deep ocean sapphire
          vec3 rawDay = texture2D(uEarthTex, eUv).rgb;
          albedo = pow(max(rawDay, vec3(0.0)), vec3(2.2));
          // Subtle natural vibrancy boost so coastal shelves & landmasses stay photographic
          float lum = dot(albedo, vec3(0.2126, 0.7152, 0.0722));
          albedo = mix(vec3(lum), albedo, 1.16);
          oceanMask = texture2D(uSpecTex, eUv).r;
        }
        if (uCloudsReady > 0.5) {
          vec2 cUv = vec2(eUv.x + 0.008, eUv.y);
          float rawC = texture2D(uCloudTex, cUv).r;
          // Wispy translucent NASA satellite clouds (never an opaque milky blanket!)
          cloudVal = smoothstep(0.14, 0.94, rawC) * 0.62;
          // Offset cloud shadow cast onto Earth's surface by sunlight angle
          float shC = texture2D(uCloudTex, vec2(cUv.x - 0.0012, clamp(cUv.y + 0.0007, 0.001, 0.999))).r;
          cloudShadow = smoothstep(0.20, 0.90, shC) * 0.34;
        }
        if (uNightReady > 0.5) {
          vec3 rawNight = texture2D(uNightTex, eUv).rgb;
          nightCol = pow(max(rawNight, vec3(0.0)), vec3(2.0)) * vec3(1.55, 1.08, 0.58);
        }

        // Earth surface direct sunlight + subtle cloud shadow
        vec3 surface = albedo * (1.0 - cloudShadow) * (vec3(0.004, 0.008, 0.018) + vec3(1.45, 1.38, 1.28) * pow(dayDiff, 0.88));

        // Warm golden-amber sunset band strictly along the terminator
        float terminator = exp(-pow((NdotL + 0.01) * 10.5, 2.0));
        surface += albedo * vec3(1.15, 0.36, 0.08) * terminator * 0.42;

        // Ocean-only Blinn-Phong solar specular glint (NASA water mask)
        vec3 H = normalize(Lsun - rd);
        float spec = pow(max(dot(N, H), 0.0), 64.0) * oceanMask * (1.0 - cloudVal * 0.95) * sunLit;
        surface += vec3(1.0, 0.92, 0.78) * spec * 0.85;

        // Real 8K NASA Black Marble city lights on the night hemisphere
        surface += nightCol * nightMask * (1.0 - cloudVal * 0.65) * 1.15;

        // Crisp 8K high-altitude clouds with sunlit brightness & sunset tint
        vec3 cloudLit = vec3(1.22, 1.24, 1.28) * (0.01 + 1.15 * pow(dayDiff, 0.82)) + vec3(0.75, 0.28, 0.08) * terminator * 0.35;
        vec3 earthCol = mix(surface, cloudLit, cloudVal);

        // Razor-thin physically-inspired Rayleigh atmospheric scattering strictly hugging the sunlit horizon limb
        float fresThin = pow(1.0 - NdotV, 4.4);
        float fresEdge = pow(1.0 - NdotV, 11.0);
        vec3 atmoCol = vec3(0.08, 0.34, 0.92) * fresThin * 0.85 + vec3(0.45, 0.82, 1.0) * fresEdge * 1.35;
        earthCol = earthCol * (1.0 - fresThin * 0.35) + atmoCol * (0.06 + 0.94 * sunLit);

        col = earthCol;
      } else if (dot(eCenter, rd) > 0.0) {
        // Crisp thin outer Rayleigh atmospheric halo skimming above Earth's curved limb
        vec3 closestP = rd * dot(eCenter, rd);
        float dCenter = length(closestP - eCenter);
        float hAtm = max(0.0, dCenter - R_e);
        vec3 limbDir = normalize(closestP - eCenter);
        float limbSun = smoothstep(-0.20, 0.35, dot(limbDir, Lsun));
        float haloSharp = exp(-hAtm * 30.0);
        float haloSoft = exp(-hAtm * 8.5);
        vec3 haloCol = vec3(0.32, 0.72, 1.0) * haloSharp * 1.15 + vec3(0.06, 0.24, 0.72) * haloSoft * 0.28;
        col += haloCol * (0.08 + 0.92 * limbSun);
      }

      // ACES filmic tone curve + proper linear-to-sRGB gamma encoding
      col = pow(acesFilm(col), vec3(1.0 / 2.2));
      gl_FragColor = vec4(col, 1.0);
    }
  `;

  // Native 8K GPU Ray-Traced Rotating Earth Globe for 3D Constellation (Walker Orbit) View
  const ORBIT_FS = `
    precision highp float;
    varying vec2 vUv;
    uniform vec2 uViewport;
    uniform float uGlobeRadiusPx;
    uniform float uYaw;
    uniform float uPitch;
    uniform sampler2D uEarthTex;
    uniform sampler2D uCloudTex;
    uniform sampler2D uNightTex;
    uniform sampler2D uSpecTex;
    uniform float uEarthReady;
    uniform float uCloudsReady;
    uniform float uNightReady;

    float hash(vec2 p) {
      return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
    }

    vec3 acesFilm(vec3 x) {
      return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
    }

    vec3 shadeEarthSample(vec2 p, float cyaw, float syaw, float cp, float sp) {
      float r2 = dot(p, p);
      float vx = p.x;
      float vz = p.y;
      float vy = -sqrt(max(0.0, 1.0 - r2));

      // Exact inverse of project3D rotation to recover Earth-fixed 3D normal W
      float y1 = vy * cp + vz * sp;
      float z1 = -vy * sp + vz * cp;
      float x1 = vx;
      vec3 W = normalize(vec3(x1 * cyaw + y1 * syaw, -x1 * syaw + y1 * cyaw, z1));

      float lon = atan(W.y, W.x) + 2.05;
      float lat = asin(clamp(W.z, -1.0, 1.0));
      vec2 eUv = vec2(lon / 6.28318530718 + 0.5, clamp(0.5 - lat / 3.14159265359, 0.001, 0.999));

      // View-space sunlight (upper-left-front) so day/night terminator + night city lights always look dramatic
      vec3 Vn = vec3(vx, vy, vz);
      vec3 Lsun = normalize(vec3(-0.62, -0.66, 0.42));
      float NdotL = dot(Vn, Lsun);
      float NdotV = max(-vy, 0.0);
      float sunLit = smoothstep(-0.08, 0.22, NdotL);
      float dayDiff = max(NdotL, 0.0);
      float nightMask = smoothstep(0.06, -0.20, NdotL);

      vec3 albedo = vec3(0.015, 0.055, 0.16);
      float cloudVal = 0.0;
      float cloudShadow = 0.0;
      float oceanMask = 0.6;
      vec3 nightCol = vec3(0.0);

      if (uEarthReady > 0.5) {
        vec3 rawDay = texture2D(uEarthTex, eUv).rgb;
        albedo = pow(max(rawDay, vec3(0.0)), vec3(2.2));
        float lum = dot(albedo, vec3(0.2126, 0.7152, 0.0722));
        albedo = mix(vec3(lum), albedo, 1.18);
        oceanMask = texture2D(uSpecTex, eUv).r;
      }
      if (uCloudsReady > 0.5) {
        float rawC = texture2D(uCloudTex, eUv).r;
        cloudVal = smoothstep(0.14, 0.94, rawC) * 0.60;
        float shC = texture2D(uCloudTex, vec2(eUv.x + 0.0016, clamp(eUv.y + 0.0008, 0.001, 0.999))).r;
        cloudShadow = smoothstep(0.20, 0.90, shC) * 0.30;
      }
      if (uNightReady > 0.5) {
        vec3 rawNight = texture2D(uNightTex, eUv).rgb;
        nightCol = pow(max(rawNight, vec3(0.0)), vec3(1.9)) * vec3(1.75, 1.15, 0.58);
      }

      vec3 surface = albedo * (1.0 - cloudShadow) * (vec3(0.003, 0.006, 0.014) + vec3(1.48, 1.40, 1.30) * pow(dayDiff, 0.88));

      // Subtle warm twilight along day-night terminator
      float terminator = exp(-pow((NdotL + 0.01) * 11.0, 2.0));
      surface += albedo * vec3(0.95, 0.30, 0.07) * terminator * 0.36;

      // Ocean-only Blinn-Phong solar glint
      vec3 Vview = vec3(0.0, -1.0, 0.0);
      vec3 H = normalize(Lsun + Vview);
      float spec = pow(max(dot(Vn, H), 0.0), 56.0) * oceanMask * (1.0 - cloudVal * 0.95) * sunLit;
      surface += vec3(1.0, 0.92, 0.78) * spec * 0.78;

      // Real 8K NASA Black Marble city lights on dark hemisphere!
      surface += nightCol * nightMask * (1.0 - cloudVal * 0.65) * 1.45;

      // Real 8K translucent clouds
      vec3 cloudLit = vec3(1.24, 1.26, 1.30) * (0.008 + 1.18 * pow(dayDiff, 0.84)) + vec3(0.75, 0.26, 0.07) * terminator * 0.30;
      vec3 earthCol = mix(surface, cloudLit, cloudVal);

      // Thin crisp Rayleigh atmospheric rim
      float fresThin = pow(1.0 - NdotV, 3.8);
      float fresEdge = pow(1.0 - NdotV, 10.0);
      vec3 atmoCol = vec3(0.08, 0.38, 0.96) * fresThin * 0.92 + vec3(0.42, 0.82, 1.0) * fresEdge * 1.35;
      earthCol = earthCol * (1.0 - fresThin * 0.30) + atmoCol * (0.08 + 0.92 * sunLit);
      return earthCol;
    }

    void main() {
      vec2 fragOffset = gl_FragCoord.xy - 0.5 * uViewport;
      vec2 p = fragOffset / max(1.0, uGlobeRadiusPx);
      float r = length(p);

      // Crisp obsidian space background + starfield
      vec3 bg = vec3(0.0022, 0.0028, 0.0046);
      vec2 starGrid = floor(gl_FragCoord.xy * 0.14);
      vec2 starFrac = fract(gl_FragCoord.xy * 0.14) - 0.5;
      float sr = hash(starGrid);
      if (sr > 0.986) {
        float sd = length(starFrac);
        float st = smoothstep(0.26, 0.02, sd) * ((sr - 0.986) / 0.014);
        vec3 stint = sr > 0.995 ? vec3(0.72, 0.86, 1.0) : vec3(0.94, 0.96, 1.0);
        bg += stint * st * st * 0.55;
      }

      // Outer atmospheric glow halo around the Earth sphere
      vec2 pDir = p / max(r, 1e-4);
      vec3 Lsun = normalize(vec3(-0.62, -0.66, 0.42));
      float limbSun = smoothstep(-0.25, 0.45, dot(vec3(pDir.x, 0.0, pDir.y), Lsun));
      float h = max(0.0, r - 1.0);
      vec3 halo = (vec3(0.28, 0.68, 1.0) * exp(-h * 22.0) * 1.15 + vec3(0.06, 0.24, 0.72) * exp(-h * 6.5) * 0.34) * (0.14 + 0.86 * limbSun);

      vec3 col = bg + halo;
      if (r < 1.012) {
        float cyaw = cos(uYaw), syaw = sin(uYaw);
        float cp = cos(uPitch), sp = sin(uPitch);
        // 4-tap rotated-grid supersampling eliminates minification shimmer & mip seams at full 8K sharpness!
        float dp = 0.34 / max(1.0, uGlobeRadiusPx);
        vec2 o1 = p + vec2(dp, 0.35 * dp);
        vec2 o2 = p + vec2(-dp, -0.35 * dp);
        vec2 o3 = p + vec2(-0.35 * dp, dp);
        vec2 o4 = p + vec2(0.35 * dp, -dp);
        vec3 earthCol = 0.25 * (
          shadeEarthSample(o1 / max(1.0, length(o1) + 1e-5), cyaw, syaw, cp, sp) +
          shadeEarthSample(o2 / max(1.0, length(o2) + 1e-5), cyaw, syaw, cp, sp) +
          shadeEarthSample(o3 / max(1.0, length(o3) + 1e-5), cyaw, syaw, cp, sp) +
          shadeEarthSample(o4 / max(1.0, length(o4) + 1e-5), cyaw, syaw, cp, sp)
        );
        float aa = 1.0 - smoothstep(1.0 - 1.5 / max(1.0, uGlobeRadiusPx), 1.0 + 0.6 / max(1.0, uGlobeRadiusPx), r);
        col = mix(bg + halo, earthCol, aa);
      }

      col = pow(acesFilm(col), vec3(1.0 / 2.2));
      gl_FragColor = vec4(col, 1.0);
    }
  `;

  const OBJ_VS = `
    attribute vec3 aPos;
    attribute vec3 aNorm;
    attribute vec2 aUv;
    uniform mat4 uMVP;
    uniform mat4 uModel;
    varying vec3 vWorldPos;
    varying vec3 vNorm;
    varying vec2 vUv;
    void main() {
      vec4 wp = uModel * vec4(aPos, 1.0);
      vWorldPos = wp.xyz;
      vNorm = normalize(mat3(uModel) * aNorm);
      vUv = aUv;
      gl_Position = uMVP * wp;
    }
  `;

  const OBJ_FS = `
    precision highp float;
    varying vec3 vWorldPos;
    varying vec3 vNorm;
    varying vec2 vUv;

    uniform sampler2D uTex;
    uniform vec3 uCamPos;
    uniform vec3 uTint;
    uniform float uMetal;
    uniform float uRough;
    uniform float uAlpha;
    uniform float uUvScale;
    uniform float uSelected;

    void main() {
      vec3 N = normalize(vNorm);
      // Handle double-sided thin geometry cleanly
      if (!gl_FrontFacing) N = -N;
      vec3 V = normalize(uCamPos - vWorldPos);

      vec3 texCol = texture2D(uTex, vUv * uUvScale).rgb * uTint;

      // 1. Harsh unfiltered Space Sunlight (warm white)
      vec3 Lsun = normalize(vec3(0.62, -0.58, 0.72));
      float NdotL = max(dot(N, Lsun), 0.0);
      vec3 Hsun = normalize(Lsun + V);
      float shininess = mix(14.0, 96.0, 1.0 - uRough);
      float specSun = pow(max(dot(N, Hsun), 0.0), shininess) * mix(0.28, 1.35, uMetal);

      // 2. Earthshine Albedo Bounce Light (soft cyan-blue from nadir/below)
      vec3 Learth = normalize(vec3(-0.35, 0.45, -0.82));
      float NdotE = max(dot(N, Learth), 0.0);
      vec3 earthBounce = vec3(0.22, 0.62, 0.96) * NdotE * 0.44;

      // 3. Secondary Rim / Starlight Fill
      float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.0);
      vec3 rimCol = mix(vec3(0.24, 0.68, 1.0), texCol * 1.4, uMetal) * fresnel * 0.45;

      vec3 sunLight = vec3(1.06, 1.02, 0.95);
      vec3 ambient = texCol * vec3(0.11, 0.14, 0.21);
      vec3 diffuse = texCol * (sunLight * NdotL * 1.12 + earthBounce);
      vec3 specColor = mix(vec3(1.0), texCol * 1.25 + 0.15, uMetal);
      vec3 specular = specColor * sunLight * specSun;

      vec3 color = ambient + diffuse + specular + rimCol;

      // Selection rim pulse highlight
      if (uSelected > 0.5) {
        color += vec3(0.0, 0.85, 1.0) * (0.18 + 0.55 * fresnel);
      }

      // Subtle ACES-like filmic tone curve for metallic highlights
      color = (color * (2.51 * color + 0.03)) / (color * (2.43 * color + 0.59) + 0.14);
      gl_FragColor = vec4(clamp(color, 0.0, 1.0), uAlpha);
    }
  `;

  // Professional CAE Continuous Thermal Contour & Isotherm Fragment Shader (Thermal Desktop / ESATAN style)
  const THERM_FS = `
    precision highp float;
    varying vec3 vWorldPos;
    varying vec3 vNorm;
    varying vec2 vUv;

    uniform sampler2D uFieldTex;
    uniform vec3 uCamPos;
    uniform float uIsUniform;
    uniform float uUniformVal;
    uniform float uSurfMin;
    uniform float uSurfMax;
    uniform float uScaleMin;
    uniform float uScaleMax;
    uniform float uInvertScale;
    uniform float uShowIso;
    uniform float uIsoStep;
    uniform float uAlpha;
    uniform float uSelected;
    uniform float uNeutralGray;

    vec3 caeColormap(float t) {
      // Scientific 6-stop CAE Turbo/Rainbow colormap: Deep Royal Blue -> Cyan -> Emerald -> Yellow -> Orange -> Crimson
      t = clamp(t, 0.0, 1.0);
      vec3 c0 = vec3(0.114, 0.306, 0.847); // #1d4ed8
      vec3 c1 = vec3(0.024, 0.714, 0.831); // #06b6d4
      vec3 c2 = vec3(0.063, 0.725, 0.506); // #10b981
      vec3 c3 = vec3(0.918, 0.702, 0.031); // #eab308
      vec3 c4 = vec3(0.976, 0.451, 0.086); // #f97316
      vec3 c5 = vec3(0.863, 0.149, 0.149); // #dc2626
      if (t < 0.22) return mix(c0, c1, t / 0.22);
      if (t < 0.44) return mix(c1, c2, (t - 0.22) / 0.22);
      if (t < 0.66) return mix(c2, c3, (t - 0.44) / 0.22);
      if (t < 0.84) return mix(c3, c4, (t - 0.66) / 0.18);
      return mix(c4, c5, (t - 0.84) / 0.16);
    }

    void main() {
      vec3 N = normalize(vNorm);
      if (!gl_FrontFacing) N = -N;
      vec3 V = normalize(uCamPos - vWorldPos);
      vec3 Lkey = normalize(vec3(0.55, -0.60, 0.75));
      float NdotL = max(dot(N, Lkey), 0.0);
      float fres = pow(1.0 - max(dot(N, V), 0.0), 3.0);
      // Clean CAE 3D shading that preserves true colormap hue fidelity while giving crisp 3D volume
      float shade = 0.74 + 0.26 * NdotL;

      if (uNeutralGray > 0.5) {
        vec3 gCol = vec3(0.24, 0.27, 0.33) * shade + vec3(0.08) * fres;
        gl_FragColor = vec4(gCol, uAlpha);
        return;
      }

      float valC = uIsUniform > 0.5
        ? uUniformVal
        : mix(uSurfMin, uSurfMax, texture2D(uFieldTex, clamp(vUv, 0.002, 0.998)).r);

      float span = max(0.5, uScaleMax - uScaleMin);
      float t = clamp((valC - uScaleMin) / span, 0.0, 1.0);
      if (uInvertScale > 0.5) t = 1.0 - t;
      vec3 baseCol = caeColormap(t);

      // Anti-aliased Isotherm Contour Lines on continuous 2D-FDM surfaces
      if (uShowIso > 0.5 && uIsUniform < 0.5 && uIsoStep > 0.1) {
        float phase = abs(fract(valC / uIsoStep + 0.5) - 0.5);
        float lineMask = 1.0 - smoothstep(0.025, 0.065, phase);
        baseCol = mix(baseCol, vec3(0.06, 0.07, 0.10), lineMask * 0.58);
      }

      vec3 col = baseCol * shade + vec3(0.10, 0.12, 0.16) * fres;
      if (uSelected > 0.5) {
        col += vec3(0.95, 0.98, 1.0) * (0.14 + 0.45 * fres);
      }
      gl_FragColor = vec4(clamp(col, 0.0, 1.0), uAlpha);
    }
  `;

  function buildThermalQuadGeometry(p00, p10, p11, p01, normal) {
    // 2 triangles with exact UV [0..1]x[0..1] matching 16x16 2D-FDM (u, v) axes
    const pos = new Float32Array([
      ...p00, ...p10, ...p11,
      ...p00, ...p11, ...p01,
    ]);
    const norm = new Float32Array([
      ...normal, ...normal, ...normal,
      ...normal, ...normal, ...normal,
    ]);
    const uv = new Float32Array([
      0, 0,  1, 0,  1, 1,
      0, 0,  1, 1,  0, 1,
    ]);
    return { pos, norm, uv, count: 6 };
  }

  // ---------- Minimal 4x4 Column-Major Matrix Math ----------
  function mat4Identity() {
    return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  }
  function mat4Translate(tx, ty, tz) {
    return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, tx, ty, tz, 1]);
  }
  function mat4RotateZ(rad) {
    const c = Math.cos(rad), s = Math.sin(rad);
    return new Float32Array([c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  }
  function mat4RotateAroundZPivot(px, py, rad) {
    return mat4Mul(mat4Translate(px, py, 0), mat4Mul(mat4RotateZ(rad), mat4Translate(-px, -py, 0)));
  }
  function easeOutCubic(x) {
    const t = Math.max(0, Math.min(1, x));
    return 1 - Math.pow(1 - t, 3);
  }
  function easeInOutCubic(x) {
    const t = Math.max(0, Math.min(1, x));
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }
  function mat4Mul(a, b) {
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      for (let r = 0; r < 4; r++) {
        out[c * 4 + r] =
          a[0 * 4 + r] * b[c * 4 + 0] +
          a[1 * 4 + r] * b[c * 4 + 1] +
          a[2 * 4 + r] * b[c * 4 + 2] +
          a[3 * 4 + r] * b[c * 4 + 3];
      }
    }
    return out;
  }
  function mat4Perspective(fovRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, (2 * far * near) * nf, 0,
    ]);
  }
  function mat4LookAt(eye, target, up) {
    let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
    let zl = Math.hypot(zx, zy, zz) || 1;
    zx /= zl; zy /= zl; zz /= zl;
    let xx = up[1] * zz - up[2] * zy;
    let xy = up[2] * zx - up[0] * zz;
    let xz = up[0] * zy - up[1] * zx;
    let xl = Math.hypot(xx, xy, xz) || 1;
    xx /= xl; xy /= xl; xz /= xl;
    const yx = zy * xz - zz * xy;
    const yy = zz * xx - zx * xz;
    const yz = zx * xy - zy * xx;
    return new Float32Array([
      xx, yx, zx, 0,
      xy, yy, zy, 0,
      xz, yz, zz, 0,
      -(xx * eye[0] + xy * eye[1] + xz * eye[2]),
      -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
      -(zx * eye[0] + zy * eye[1] + zz * eye[2]),
      1,
    ]);
  }

  // ---------- Procedural 256x256 Aerospace PBR Texture Generators ----------
  function makeCanvasTex(gl, drawFn) {
    const cv = document.createElement("canvas");
    cv.width = 256;
    cv.height = 256;
    drawFn(cv.getContext("2d"), 256);
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, cv);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
    return tex;
  }

  function createAerospaceTextures(gl) {
    // 1. Gold Kapton MLI Crinkled Foil
    const mliGold = makeCanvasTex(gl, (c, s) => {
      c.fillStyle = "#b87e14";
      c.fillRect(0, 0, s, s);
      // Faceted crinkled foil triangles
      const step = 32;
      const pts = [];
      for (let y = 0; y <= s / step; y++) {
        const row = [];
        for (let x = 0; x <= s / step; x++) {
          const jx = (x === 0 || x === s / step) ? 0 : (Math.sin(x * 12.7 + y * 31.1) * 9);
          const jy = (y === 0 || y === s / step) ? 0 : (Math.cos(x * 23.3 + y * 17.9) * 9);
          row.push([x * step + jx, y * step + jy]);
        }
        pts.push(row);
      }
      for (let y = 0; y < s / step; y++) {
        for (let x = 0; x < s / step; x++) {
          const p00 = pts[y][x], p10 = pts[y][x + 1], p01 = pts[y + 1][x], p11 = pts[y + 1][x + 1];
          [[p00, p10, p11], [p00, p11, p01]].forEach((tri, k) => {
            const v = Math.sin(x * 7.3 + y * 19.1 + k * 4.7) * 0.5 + 0.5;
            const r = Math.round(145 + v * 108);
            const g = Math.round(96 + v * 112);
            const b = Math.round(14 + v * 52);
            c.fillStyle = `rgb(${r},${g},${b})`;
            c.beginPath();
            c.moveTo(tri[0][0], tri[0][1]);
            c.lineTo(tri[1][0], tri[1][1]);
            c.lineTo(tri[2][0], tri[2][1]);
            c.closePath();
            c.fill();
            c.strokeStyle = "rgba(255,235,160,0.18)";
            c.lineWidth = 0.7;
            c.stroke();
          });
        }
      }
      // Subtle Kapton quilting seams
      c.strokeStyle = "rgba(90, 52, 6, 0.45)";
      c.lineWidth = 1.5;
      for (let k = 0; k < s; k += 64) {
        c.beginPath(); c.moveTo(k, 0); c.lineTo(k, s); c.stroke();
        c.beginPath(); c.moveTo(0, k); c.lineTo(s, k); c.stroke();
      }
    });

    // 2. GaAs Triple-Junction Photovoltaic Solar Array
    const solarGaAs = makeCanvasTex(gl, (c, s) => {
      c.fillStyle = "#081229";
      c.fillRect(0, 0, s, s);
      const cols = 4, rows = 8;
      const cw = s / cols, ch = s / rows;
      for (let r = 0; r < rows; r++) {
        for (let col = 0; col < cols; col++) {
          const x = col * cw + 2, y = r * ch + 2, w = cw - 4, h = ch - 4;
          const g = c.createLinearGradient(x, y, x + w, y + h);
          g.addColorStop(0, "#10285e");
          g.addColorStop(0.5, "#193c85");
          g.addColorStop(1, "#0d204d");
          c.fillStyle = g;
          c.fillRect(x, y, w, h);
          // Fine silver collector fingers
          c.strokeStyle = "rgba(186, 230, 253, 0.25)";
          c.lineWidth = 0.7;
          for (let fy = y + 5; fy < y + h; fy += 6) {
            c.beginPath(); c.moveTo(x, fy); c.lineTo(x + w, fy); c.stroke();
          }
          // Silver interconnect busbars
          c.fillStyle = "rgba(226, 232, 240, 0.72)";
          c.fillRect(x + w * 0.28, y, 1.4, h);
          c.fillRect(x + w * 0.72, y, 1.4, h);
          // Cropped GaAs corner silver tabs
          c.fillStyle = "#e2e8f0";
          c.beginPath(); c.moveTo(x, y); c.lineTo(x + 6, y); c.lineTo(x, y + 6); c.closePath(); c.fill();
        }
      }
    });

    // 3. OSR Optical Solar Reflector Thermal Radiator Tiles
    const osrRadiator = makeCanvasTex(gl, (c, s) => {
      c.fillStyle = "#c9d9e8";
      c.fillRect(0, 0, s, s);
      const step = 32;
      for (let y = 0; y < s; y += step) {
        for (let x = 0; x < s; x += step) {
          const v = (Math.sin(x * 0.3 + y * 0.7) * 0.5 + 0.5) * 18;
          c.fillStyle = `rgb(${212 + v}, ${226 + v}, ${238 + v * 0.8})`;
          c.fillRect(x + 1.5, y + 1.5, step - 3, step - 3);
        }
      }
      c.strokeStyle = "rgba(71, 85, 105, 0.35)";
      c.lineWidth = 1;
      for (let k = 0; k <= s; k += step) {
        c.beginPath(); c.moveTo(k, 0); c.lineTo(k, s); c.stroke();
        c.beginPath(); c.moveTo(0, k); c.lineTo(s, k); c.stroke();
      }
    });

    // 4. Brushed Aerospace Aluminum / Titanium
    const brushedMetal = makeCanvasTex(gl, (c, s) => {
      c.fillStyle = "#b8c4d0";
      c.fillRect(0, 0, s, s);
      for (let y = 0; y < s; y += 2) {
        const v = 165 + Math.round((Math.sin(y * 1.9) * 0.5 + Math.cos(y * 7.3) * 0.5) * 26);
        c.fillStyle = `rgb(${v}, ${v + 6}, ${v + 12})`;
        c.fillRect(0, y, s, 2);
      }
      // Subtle machined frame border & bolt heads
      c.strokeStyle = "rgba(30, 41, 59, 0.35)";
      c.lineWidth = 3;
      c.strokeRect(4, 4, s - 8, s - 8);
      c.fillStyle = "rgba(51, 65, 85, 0.65)";
      [[16, 16], [s - 16, 16], [16, s - 16], [s - 16, s - 16]].forEach(([bx, by]) => {
        c.beginPath(); c.arc(bx, by, 4, 0, Math.PI * 2); c.fill();
      });
    });

    // 5. PICA Carbon-Phenolic Ablator / Woven Carbon Fiber
    const carbonPica = makeCanvasTex(gl, (c, s) => {
      c.fillStyle = "#2b303a";
      c.fillRect(0, 0, s, s);
      const step = 16;
      for (let y = 0; y < s; y += step) {
        for (let x = 0; x < s; x += step) {
          const alt = ((x / step + y / step) % 2) === 0;
          c.fillStyle = alt ? "#383f4d" : "#242933";
          c.fillRect(x, y, step, step);
          c.fillStyle = "rgba(255,255,255,0.04)";
          c.fillRect(x + 2, y + 2, step - 4, 3);
        }
      }
    });

    // 6. Coated Sapphire Optical / Pressurized Bio-Lab Shell
    const opticsGlass = makeCanvasTex(gl, (c, s) => {
      const g = c.createLinearGradient(0, 0, s, s);
      g.addColorStop(0, "#0c4a6e");
      g.addColorStop(0.45, "#0284c7");
      g.addColorStop(0.75, "#38bdf8");
      g.addColorStop(1, "#082f49");
      c.fillStyle = g;
      c.fillRect(0, 0, s, s);
      c.strokeStyle = "rgba(186, 230, 253, 0.25)";
      c.lineWidth = 2;
      c.beginPath(); c.arc(s * 0.5, s * 0.5, s * 0.36, 0, Math.PI * 2); c.stroke();
    });

    return { mliGold, solarGaAs, osrRadiator, brushedMetal, carbonPica, opticsGlass };
  }

  // ---------- Geometry Builders (Positions + Normals + UVs) ----------
  function appendTriangle(pos, norm, uv, a, b, c) {
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
    const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    let nx = uy * vz - uz * vy;
    let ny = uz * vx - ux * vz;
    let nz = ux * vy - uy * vx;
    const mag = Math.hypot(nx, ny, nz) || 1.0;
    nx /= mag; ny /= mag; nz /= mag;

    // Box-projected UV from dominant normal axis
    const ax = Math.abs(nx), ay = Math.abs(ny), az = Math.abs(nz);
    const uvOf = (p) => {
      if (az >= ax && az >= ay) return [p[0] * 2.5 + 0.5, p[1] * 2.5 + 0.5];
      if (ax >= ay && ax >= az) return [p[1] * 2.5 + 0.5, p[2] * 2.5 + 0.5];
      return [p[0] * 2.5 + 0.5, p[2] * 2.5 + 0.5];
    };
    [a, b, c].forEach((p) => {
      pos.push(p[0], p[1], p[2]);
      norm.push(nx, ny, nz);
      const t = uvOf(p);
      uv.push(t[0], t[1]);
    });
  }

  function buildBoxGeometry(center, dims) {
    const [cx, cy, cz] = center;
    const [hx, hy, hz] = [dims[0] * 0.5, dims[1] * 0.5, dims[2] * 0.5];
    const v = [
      [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz],
      [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz],
      [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz],
      [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz],
    ];
    const faces = [
      { idx: [0, 3, 2, 1], n: [0, 0, -1] }, // -Z
      { idx: [4, 5, 6, 7], n: [0, 0, 1] },  // +Z
      { idx: [0, 1, 5, 4], n: [0, -1, 0] }, // -Y
      { idx: [2, 3, 7, 6], n: [0, 1, 0] },  // +Y
      { idx: [0, 4, 7, 3], n: [-1, 0, 0] }, // -X
      { idx: [1, 2, 6, 5], n: [1, 0, 0] },  // +X
    ];
    const pos = [], norm = [], uv = [];
    faces.forEach((f) => {
      const [i0, i1, i2, i3] = f.idx;
      const n = f.n;
      const uvs = [[0, 0], [1, 0], [1, 1], [0, 1]];
      [[v[i0], uvs[0]], [v[i1], uvs[1]], [v[i2], uvs[2]],
       [v[i0], uvs[0]], [v[i2], uvs[2]], [v[i3], uvs[3]]].forEach(([pt, t]) => {
        pos.push(pt[0], pt[1], pt[2]);
        norm.push(n[0], n[1], n[2]);
        uv.push(t[0], t[1]);
      });
    });
    return { pos: new Float32Array(pos), norm: new Float32Array(norm), uv: new Float32Array(uv), count: pos.length / 3 };
  }

  function buildMeshGeometry(tris) {
    const pos = [], norm = [], uv = [];
    for (let i = 0; i < tris.length; i++) {
      appendTriangle(pos, norm, uv, tris[i][0], tris[i][1], tris[i][2]);
    }
    return { pos: new Float32Array(pos), norm: new Float32Array(norm), uv: new Float32Array(uv), count: pos.length / 3 };
  }

  function buildRingGeometry(center, rInner, rOuter, height, segs = 24) {
    const [cx, cy, cz] = center;
    const hz = height * 0.5;
    const pos = [], norm = [], uv = [];
    for (let i = 0; i < segs; i++) {
      const a0 = (i / segs) * Math.PI * 2;
      const a1 = ((i + 1) / segs) * Math.PI * 2;
      const c0 = Math.cos(a0), s0 = Math.sin(a0);
      const c1 = Math.cos(a1), s1 = Math.sin(a1);
      const o0b = [cx + rOuter * c0, cy + rOuter * s0, cz - hz];
      const o1b = [cx + rOuter * c1, cy + rOuter * s1, cz - hz];
      const o1t = [cx + rOuter * c1, cy + rOuter * s1, cz + hz];
      const o0t = [cx + rOuter * c0, cy + rOuter * s0, cz + hz];
      const i0b = [cx + rInner * c0, cy + rInner * s0, cz - hz];
      const i1b = [cx + rInner * c1, cy + rInner * s1, cz - hz];
      const i1t = [cx + rInner * c1, cy + rInner * s1, cz + hz];
      const i0t = [cx + rInner * c0, cy + rInner * s0, cz + hz];
      // Outer cylindrical wall
      appendTriangle(pos, norm, uv, o0b, o1b, o1t);
      appendTriangle(pos, norm, uv, o0b, o1t, o0t);
      // Inner cylindrical wall
      appendTriangle(pos, norm, uv, i1b, i0b, i0t);
      appendTriangle(pos, norm, uv, i1b, i0t, i1t);
      // Top & bottom flanges
      appendTriangle(pos, norm, uv, i0t, o0t, o1t);
      appendTriangle(pos, norm, uv, i0t, o1t, i1t);
      appendTriangle(pos, norm, uv, o0b, i0b, i1b);
      appendTriangle(pos, norm, uv, o0b, i1b, o1b);
    }
    return { pos: new Float32Array(pos), norm: new Float32Array(norm), uv: new Float32Array(uv), count: pos.length / 3 };
  }

  function buildHarnessGeometry(routes, radius = 0.0055) {
    const pos = [], norm = [], uv = [];
    for (let r = 0; r < routes.length; r++) {
      const pts = routes[r].points || [];
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
        const len = Math.hypot(dx, dy, dz);
        if (len < 1e-4) continue;
        const cx = 0.5 * (a[0] + b[0]), cy = 0.5 * (a[1] + b[1]), cz = 0.5 * (a[2] + b[2]);
        const sx = Math.max(radius * 2, Math.abs(dx) + radius * 1.4);
        const sy = Math.max(radius * 2, Math.abs(dy) + radius * 1.4);
        const sz = Math.max(radius * 2, Math.abs(dz) + radius * 1.4);
        const g = buildBoxGeometry([cx, cy, cz], [sx, sy, sz]);
        for (let k = 0; k < g.pos.length; k++) pos.push(g.pos[k]);
        for (let k = 0; k < g.norm.length; k++) norm.push(g.norm[k]);
        for (let k = 0; k < g.uv.length; k++) uv.push(g.uv[k]);
      }
    }
    return { pos: new Float32Array(pos), norm: new Float32Array(norm), uv: new Float32Array(uv), count: pos.length / 3 };
  }

  // ---------- Main PBR WebGL Renderer Class ----------
  class SatellitePBRRenderer {
    constructor(canvas) {
      this.canvas = canvas;
      this.gl = canvas.getContext("webgl", {
        antialias: true,
        alpha: false,
        preserveDrawingBuffer: true, // Enables 1-click high-res PNG export!
      });
      if (!this.gl) {
        this.supported = false;
        return;
      }
      this.supported = true;
      this.geomCache = new WeakMap();
      this.earthFlags = { day: false, clouds: false, night: false };
      this.lastRenderMode = "pbr";
      this.lastRenderArgs = null;
      this.lastOrbitArgs = null;
      this.initShaders();
      this.textures = createAerospaceTextures(this.gl);
      this.earthTextures = this.loadEarthTextures();
      this.initBuffers();
    }

    loadEarthTextures() {
      const gl = this.gl;
      const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE) || 4096;
      const makeTex = (url, fallback, flagKey) => {
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(fallback));
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        const img = new Image();
        img.onload = () => {
          let src = img;
          // Auto-guard if GPU MAX_TEXTURE_SIZE is smaller than 8192 (e.g., 4096 on older GPUs)
          if (img.width > maxTex || img.height > maxTex) {
            const scale = Math.min(maxTex / img.width, maxTex / img.height);
            const cv = document.createElement("canvas");
            cv.width = Math.max(2, Math.floor(img.width * scale));
            cv.height = Math.max(2, Math.floor(img.height * scale));
            cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
            src = cv;
          }
          gl.bindTexture(gl.TEXTURE_2D, tex);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
          if (flagKey) this.earthFlags[flagKey] = true;
          if (this.lastRenderMode === "orbit" && this.lastOrbitArgs) {
            this.renderOrbitGlobe(...this.lastOrbitArgs);
          } else if (this.lastRenderMode === "pbr" && this.lastRenderArgs) {
            this.render(...this.lastRenderArgs);
          }
        };
        img.src = url;
        return tex;
      };
      return {
        day: makeTex("/assets/earth_day_8k.jpg", [14, 42, 92, 255], "day"),
        clouds: makeTex("/assets/earth_clouds_8k.jpg", [0, 0, 0, 255], "clouds"),
        night: makeTex("/assets/earth_night_8k.jpg", [0, 0, 0, 255], "night"),
        spec: makeTex("/assets/earth_specular_2048.jpg", [140, 140, 140, 255], null),
      };
    }

    compileShader(type, src) {
      const gl = this.gl;
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        console.error("WebGL Shader Error:", gl.getShaderInfoLog(sh));
      }
      return sh;
    }

    createProgram(vsSrc, fsSrc) {
      const gl = this.gl;
      const prog = gl.createProgram();
      gl.attachShader(prog, this.compileShader(gl.VERTEX_SHADER, vsSrc));
      gl.attachShader(prog, this.compileShader(gl.FRAGMENT_SHADER, fsSrc));
      gl.linkProgram(prog);
      return prog;
    }

    initShaders() {
      const gl = this.gl;
      this.skyProg = this.createProgram(SKY_VS, SKY_FS);
      this.orbitProg = this.createProgram(SKY_VS, ORBIT_FS);
      this.objProg = this.createProgram(OBJ_VS, OBJ_FS);
      this.thermProg = this.createProgram(OBJ_VS, THERM_FS);
      this.thermTexCache = {};
      this.skyLoc = {
        aPos: gl.getAttribLocation(this.skyProg, "aPos"),
        uCam: gl.getUniformLocation(this.skyProg, "uCam"),
        uAspect: gl.getUniformLocation(this.skyProg, "uAspect"),
        uFovTan: gl.getUniformLocation(this.skyProg, "uFovTan"),
        uCamFwd: gl.getUniformLocation(this.skyProg, "uCamFwd"),
        uCamRight: gl.getUniformLocation(this.skyProg, "uCamRight"),
        uCamUp: gl.getUniformLocation(this.skyProg, "uCamUp"),
        uEarthTex: gl.getUniformLocation(this.skyProg, "uEarthTex"),
        uCloudTex: gl.getUniformLocation(this.skyProg, "uCloudTex"),
        uNightTex: gl.getUniformLocation(this.skyProg, "uNightTex"),
        uSpecTex: gl.getUniformLocation(this.skyProg, "uSpecTex"),
        uEarthReady: gl.getUniformLocation(this.skyProg, "uEarthReady"),
        uCloudsReady: gl.getUniformLocation(this.skyProg, "uCloudsReady"),
        uNightReady: gl.getUniformLocation(this.skyProg, "uNightReady"),
      };
      this.orbitLoc = {
        aPos: gl.getAttribLocation(this.orbitProg, "aPos"),
        uViewport: gl.getUniformLocation(this.orbitProg, "uViewport"),
        uGlobeRadiusPx: gl.getUniformLocation(this.orbitProg, "uGlobeRadiusPx"),
        uYaw: gl.getUniformLocation(this.orbitProg, "uYaw"),
        uPitch: gl.getUniformLocation(this.orbitProg, "uPitch"),
        uEarthTex: gl.getUniformLocation(this.orbitProg, "uEarthTex"),
        uCloudTex: gl.getUniformLocation(this.orbitProg, "uCloudTex"),
        uNightTex: gl.getUniformLocation(this.orbitProg, "uNightTex"),
        uSpecTex: gl.getUniformLocation(this.orbitProg, "uSpecTex"),
        uEarthReady: gl.getUniformLocation(this.orbitProg, "uEarthReady"),
        uCloudsReady: gl.getUniformLocation(this.orbitProg, "uCloudsReady"),
        uNightReady: gl.getUniformLocation(this.orbitProg, "uNightReady"),
      };
      this.objLoc = {
        aPos: gl.getAttribLocation(this.objProg, "aPos"),
        aNorm: gl.getAttribLocation(this.objProg, "aNorm"),
        aUv: gl.getAttribLocation(this.objProg, "aUv"),
        uMVP: gl.getUniformLocation(this.objProg, "uMVP"),
        uModel: gl.getUniformLocation(this.objProg, "uModel"),
        uTex: gl.getUniformLocation(this.objProg, "uTex"),
        uCamPos: gl.getUniformLocation(this.objProg, "uCamPos"),
        uTint: gl.getUniformLocation(this.objProg, "uTint"),
        uMetal: gl.getUniformLocation(this.objProg, "uMetal"),
        uRough: gl.getUniformLocation(this.objProg, "uRough"),
        uAlpha: gl.getUniformLocation(this.objProg, "uAlpha"),
        uUvScale: gl.getUniformLocation(this.objProg, "uUvScale"),
        uSelected: gl.getUniformLocation(this.objProg, "uSelected"),
      };
      this.thermLoc = {
        aPos: gl.getAttribLocation(this.thermProg, "aPos"),
        aNorm: gl.getAttribLocation(this.thermProg, "aNorm"),
        aUv: gl.getAttribLocation(this.thermProg, "aUv"),
        uMVP: gl.getUniformLocation(this.thermProg, "uMVP"),
        uModel: gl.getUniformLocation(this.thermProg, "uModel"),
        uFieldTex: gl.getUniformLocation(this.thermProg, "uFieldTex"),
        uCamPos: gl.getUniformLocation(this.thermProg, "uCamPos"),
        uIsUniform: gl.getUniformLocation(this.thermProg, "uIsUniform"),
        uUniformVal: gl.getUniformLocation(this.thermProg, "uUniformVal"),
        uSurfMin: gl.getUniformLocation(this.thermProg, "uSurfMin"),
        uSurfMax: gl.getUniformLocation(this.thermProg, "uSurfMax"),
        uScaleMin: gl.getUniformLocation(this.thermProg, "uScaleMin"),
        uScaleMax: gl.getUniformLocation(this.thermProg, "uScaleMax"),
        uInvertScale: gl.getUniformLocation(this.thermProg, "uInvertScale"),
        uShowIso: gl.getUniformLocation(this.thermProg, "uShowIso"),
        uIsoStep: gl.getUniformLocation(this.thermProg, "uIsoStep"),
        uAlpha: gl.getUniformLocation(this.thermProg, "uAlpha"),
        uSelected: gl.getUniformLocation(this.thermProg, "uSelected"),
        uNeutralGray: gl.getUniformLocation(this.thermProg, "uNeutralGray"),
      };
      // 1x1 dummy texture for uniform-mode component draws
      this.dummyTex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, this.dummyTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([128, 128, 128, 255]));
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    }

    initBuffers() {
      const gl = this.gl;
      this.skyBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.skyBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);

      this.posBuf = gl.createBuffer();
      this.normBuf = gl.createBuffer();
      this.uvBuf = gl.createBuffer();
    }

    drawGeom(geom, mat, mvp, camPos) {
      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.pos, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.objLoc.aPos);
      gl.vertexAttribPointer(this.objLoc.aPos, 3, gl.FLOAT, false, 0, 0);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.normBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.norm, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.objLoc.aNorm);
      gl.vertexAttribPointer(this.objLoc.aNorm, 3, gl.FLOAT, false, 0, 0);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.uvBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.uv, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.objLoc.aUv);
      gl.vertexAttribPointer(this.objLoc.aUv, 2, gl.FLOAT, false, 0, 0);

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, mat.tex);
      gl.uniform1i(this.objLoc.uTex, 0);
      gl.uniformMatrix4fv(this.objLoc.uMVP, false, mvp);
      gl.uniformMatrix4fv(this.objLoc.uModel, false, mat4Identity());
      gl.uniform3fv(this.objLoc.uCamPos, camPos);
      gl.uniform3fv(this.objLoc.uTint, mat.tint);
      gl.uniform1f(this.objLoc.uMetal, mat.metal);
      gl.uniform1f(this.objLoc.uRough, mat.rough);
      gl.uniform1f(this.objLoc.uAlpha, mat.alpha);
      gl.uniform1f(this.objLoc.uUvScale, mat.uvScale || 1.0);
      gl.uniform1f(this.objLoc.uSelected, mat.selected ? 1.0 : 0.0);

      gl.drawArrays(gl.TRIANGLES, 0, geom.count);
    }

    uploadThermalGridTex(key, surf) {
      const gl = this.gl;
      const grid = surf.grid_c;
      const ny = grid.length;
      const nx = grid[0].length;
      const tMin = surf.t_min_c;
      const tMax = Math.max(tMin + 0.1, surf.t_max_c);
      const span = tMax - tMin;
      const buf = new Uint8Array(nx * ny * 4);
      for (let j = 0; j < ny; j++) {
        for (let i = 0; i < nx; i++) {
          const norm = Math.max(0, Math.min(1, (grid[j][i] - tMin) / span));
          const b = Math.round(norm * 255);
          const idx = (j * nx + i) * 4;
          buf[idx] = b; buf[idx + 1] = b; buf[idx + 2] = b; buf[idx + 3] = 255;
        }
      }
      let tex = this.thermTexCache[key];
      if (!tex) {
        tex = gl.createTexture();
        this.thermTexCache[key] = tex;
      }
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, nx, ny, 0, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      return { tex, tMin, tMax };
    }

    drawThermalGeom(geom, opts, mvp, camPos) {
      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.pos, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.thermLoc.aPos);
      gl.vertexAttribPointer(this.thermLoc.aPos, 3, gl.FLOAT, false, 0, 0);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.normBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.norm, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.thermLoc.aNorm);
      gl.vertexAttribPointer(this.thermLoc.aNorm, 3, gl.FLOAT, false, 0, 0);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.uvBuf);
      gl.bufferData(gl.ARRAY_BUFFER, geom.uv, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.thermLoc.aUv);
      gl.vertexAttribPointer(this.thermLoc.aUv, 2, gl.FLOAT, false, 0, 0);

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, opts.tex || this.dummyTex);
      gl.uniform1i(this.thermLoc.uFieldTex, 0);
      gl.uniformMatrix4fv(this.thermLoc.uMVP, false, mvp);
      gl.uniformMatrix4fv(this.thermLoc.uModel, false, mat4Identity());
      gl.uniform3fv(this.thermLoc.uCamPos, camPos);
      gl.uniform1f(this.thermLoc.uIsUniform, opts.isUniform ? 1.0 : 0.0);
      gl.uniform1f(this.thermLoc.uUniformVal, opts.uniformVal ?? 20.0);
      gl.uniform1f(this.thermLoc.uSurfMin, opts.surfMin ?? 0.0);
      gl.uniform1f(this.thermLoc.uSurfMax, opts.surfMax ?? 50.0);
      gl.uniform1f(this.thermLoc.uScaleMin, opts.scaleMin);
      gl.uniform1f(this.thermLoc.uScaleMax, opts.scaleMax);
      gl.uniform1f(this.thermLoc.uInvertScale, opts.invertScale ? 1.0 : 0.0);
      gl.uniform1f(this.thermLoc.uShowIso, opts.showIso ? 1.0 : 0.0);
      gl.uniform1f(this.thermLoc.uIsoStep, opts.isoStep || 5.0);
      gl.uniform1f(this.thermLoc.uAlpha, opts.alpha ?? 1.0);
      gl.uniform1f(this.thermLoc.uSelected, opts.selected ? 1.0 : 0.0);
      gl.uniform1f(this.thermLoc.uNeutralGray, opts.neutralGray ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLES, 0, geom.count);
    }

    renderThermalCAE(design, candIdx, camYaw, camPitch, camZoom, cutaway, selectedCompId, thermalOpts = {}) {
      if (!this.supported || !design) return null;
      this.lastRenderMode = "thermal";
      const gl = this.gl;
      const w = this.canvas.width;
      const h = this.canvas.height;
      const aspect = Math.max(0.5, w / Math.max(1, h));
      gl.viewport(0, 0, w, h);

      // Clean dark studio CAE background (#0a0b10) matching Thermal Desktop / Ansys dark theme
      gl.clearColor(0.039, 0.043, 0.059, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.useProgram(this.thermProg);

      const b = design.budgets;
      const cand = design.pareto_candidates[candIdx];
      const [lx, ly, lz] = b.bus_dims_m;
      const hx = lx * 0.5, hy = ly * 0.5, hz = lz * 0.5;
      let zMax = hz;
      cand.placements.forEach((p) => {
        const topZ = p.center_m[2] + p.dimensions_m[2] * 0.5;
        if (topZ > zMax) zMax = topZ;
      });
      const zCenter = (-hz + zMax) * 0.5;
      const totalH = zMax + hz;
      const baseDist = Math.max(lx, ly, totalH, 0.8) * 2.90 / Math.max(0.4, camZoom);
      const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const camPos = new Float32Array([baseDist * cp * sy, -baseDist * cp * cy, zCenter + baseDist * sp]);
      const fovRad = Math.PI / 4.2;
      const proj = mat4Perspective(fovRad, aspect, 0.05, 40.0);
      const view = mat4LookAt(camPos, [0, 0, zCenter], [0, 0, 1]);
      const mvp = mat4Mul(proj, view);

      const mode = thermalOpts.mode || "hot";       // "hot" | "cold" | "margin"
      const rangeMode = thermalOpts.range || "full"; // "full" | "bus"
      const showIso = thermalOpts.showIso !== false;
      const caseKey = mode === "cold" ? "cold" : "hot";
      const fieldPack = cand.thermal_fields_3d ? cand.thermal_fields_3d[caseKey] : null;
      const surfaces = fieldPack ? fieldPack.surfaces : {};

      // Determine exact colorbar min/max
      const compInfo = {};
      cand.thermal_report.components.forEach((c) => { compInfo[c.component_id] = c; });
      let scaleMin, scaleMax, invertScale = false;
      if (mode === "margin") {
        invertScale = true;
        scaleMin = 0.0;
        scaleMax = Math.max(25.0, ...cand.thermal_report.components.map((c) => Math.min(c.hot_margin_c, c.cold_margin_c)));
      } else if (fieldPack) {
        scaleMin = rangeMode === "bus" ? fieldPack.bus_min_c : fieldPack.full_min_c;
        scaleMax = rangeMode === "bus" ? fieldPack.bus_max_c : fieldPack.full_max_c;
      } else {
        scaleMin = mode === "cold" ? -15 : 15;
        scaleMax = mode === "cold" ? 20 : 55;
      }
      if (scaleMax - scaleMin < 4.0) { scaleMin -= 2.0; scaleMax += 2.0; }
      const isoStep = (scaleMax - scaleMin) > 55 ? 10.0 : ((scaleMax - scaleMin) > 25 ? 5.0 : 2.5);
      const common = { scaleMin, scaleMax, invertScale, showIso, isoStep };

      const drawSurface = (name, quadGeom, alpha = 1.0) => {
        if (mode === "margin" || !surfaces[name]) {
          this.drawThermalGeom(quadGeom, { ...common, isUniform: true, neutralGray: true, alpha }, mvp, camPos);
          return;
        }
        const uploaded = this.uploadThermalGridTex(`${cand.candidate_id}_${caseKey}_${name}`, surfaces[name]);
        this.drawThermalGeom(quadGeom, {
          ...common,
          isUniform: false,
          tex: uploaded.tex,
          surfMin: uploaded.tMin,
          surfMax: uploaded.tMax,
          alpha,
        }, mvp, camPos);
      };

      // 1. Deployable GaAs Solar Array Wings (continuous 16x16 root-to-tip thermal field!)
      const wingArea = b.solar_array_area_m2 / 2.0;
      const wingW = Math.min(1.0, Math.max(0.45, lz * 0.92));
      const wingL = Math.max(0.55, wingArea / wingW);
      const hw = wingW * 0.5;
      // Structural yokes (neutral gray)
      this.drawThermalGeom(buildBoxGeometry([hx + 0.04, 0, 0], [0.08, 0.03, 0.03]), { ...common, isUniform: true, neutralGray: true }, mvp, camPos);
      this.drawThermalGeom(buildBoxGeometry([-(hx + 0.04), 0, 0], [0.08, 0.03, 0.03]), { ...common, isUniform: true, neutralGray: true }, mvp, camPos);
      // Both front & back faces of solar wings so they render cleanly from every orbit angle
      const xP0 = hx + 0.08, xP1 = hx + 0.08 + wingL;
      const xM0 = -(hx + 0.08 + wingL), xM1 = -(hx + 0.08);
      drawSurface("SA_PX", buildThermalQuadGeometry([xP0, -0.008, -hw], [xP1, -0.008, -hw], [xP1, -0.008, hw], [xP0, -0.008, hw], [0, -1, 0]));
      drawSurface("SA_PX", buildThermalQuadGeometry([xP0, 0.008, -hw], [xP1, 0.008, -hw], [xP1, 0.008, hw], [xP0, 0.008, hw], [0, 1, 0]));
      drawSurface("SA_MX", buildThermalQuadGeometry([xM0, -0.008, -hw], [xM1, -0.008, -hw], [xM1, -0.008, hw], [xM0, -0.008, hw], [0, -1, 0]));
      drawSurface("SA_MX", buildThermalQuadGeometry([xM0, 0.008, -hw], [xM1, 0.008, -hw], [xM1, 0.008, hw], [xM0, 0.008, hw], [0, 1, 0]));

      // 2. Structural Skeleton & Bottom Separation Ring (clean muted titanium reference frame)
      const frameOpts = { ...common, isUniform: true, neutralGray: true };
      [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([sx, sy]) => {
        this.drawThermalGeom(buildBoxGeometry([sx * (hx - 0.009), sy * (hy - 0.009), 0], [0.018, 0.018, lz]), frameOpts, mvp, camPos);
      });
      const pafR = Math.min(lx, ly) * 0.34;
      this.drawThermalGeom(buildRingGeometry([0, 0, -hz - 0.022], pafR * 0.84, pafR, 0.044, 24), frameOpts, mvp, camPos);

      // 3. Solid 12mm Al-6061 Mid-Avionics Honeycomb Deck (16x16 localized avionics conduction plumes!)
      if (typeof cand.mid_deck_z_m === "number") {
        const zm = cand.mid_deck_z_m;
        const dx = hx - 0.014, dy = hy - 0.014;
        drawSurface("MID_DECK", buildThermalQuadGeometry([-dx, -dy, zm + 0.001], [dx, -dy, zm + 0.001], [dx, dy, zm + 0.001], [-dx, dy, zm + 0.001], [0, 0, 1]));
        drawSurface("MID_DECK", buildThermalQuadGeometry([-dx, -dy, zm - 0.012], [dx, -dy, zm - 0.012], [dx, dy, zm - 0.012], [-dx, dy, zm - 0.012], [0, 0, -1]));
      }

      // 4. Internal & External COTS Equipment (Honest single-node chassis temperature / margin risk!)
      cand.placements.forEach((p) => {
        const info = compInfo[p.id];
        const val = info
          ? (mode === "cold" ? info.temp_cold_c : (mode === "margin" ? Math.min(info.hot_margin_c, info.cold_margin_c) : info.temp_hot_c))
          : 25.0;
        let geom;
        if (Array.isArray(p.mesh_tris) && p.mesh_tris.length > 0) {
          geom = this.geomCache.get(p.mesh_tris);
          if (!geom) {
            geom = buildMeshGeometry(p.mesh_tris);
            this.geomCache.set(p.mesh_tris, geom);
          }
        } else {
          geom = buildBoxGeometry(p.center_m, p.dimensions_m);
        }
        this.drawThermalGeom(geom, {
          ...common,
          isUniform: true,
          uniformVal: val,
          selected: selectedCompId === p.id,
        }, mvp, camPos);
      });

      // 5. Continuous 16x16 2D-FDM Outer Bus Structural & OSR Radiator Panels
      // Always draw bottom (-Z), rear (+Y OSR radiator), and left (-X OSR radiator)
      drawSurface("-Z", buildThermalQuadGeometry([-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz], [0, 0, -1]));
      drawSurface("+Y", buildThermalQuadGeometry([-hx, hy, -hz], [hx, hy, -hz], [hx, hy, hz], [-hx, hy, hz], [0, 1, 0]));
      drawSurface("-X", buildThermalQuadGeometry([-hx, -hy, -hz], [-hx, hy, -hz], [-hx, hy, hz], [-hx, -hy, hz], [-1, 0, 0]));

      const hasExtTop = cand.placements.some((p) => p.mount_face === "+Z_EXTERNAL");
      if (!cutaway || hasExtTop) {
        drawSurface("+Z", buildThermalQuadGeometry([-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz], [0, 0, 1]));
      }
      if (!cutaway) {
        // Full External Thermal Desktop Skin View: all 6 panels opaque with continuous 16x16 contours + isotherms!
        drawSurface("+X", buildThermalQuadGeometry([hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz], [hx, -hy, hz], [1, 0, 0]));
        drawSurface("-Y", buildThermalQuadGeometry([-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz], [0, -1, 0]));
      }

      // Return exact camera projection helper so 2D overlay can place pixel-accurate CAE temperature probes!
      const projectPt = (pt) => {
        const x = pt[0], y = pt[1], z = pt[2];
        const cx4 = mvp[0] * x + mvp[4] * y + mvp[8] * z + mvp[12];
        const cy4 = mvp[1] * x + mvp[5] * y + mvp[9] * z + mvp[13];
        const cw4 = mvp[3] * x + mvp[7] * y + mvp[11] * z + mvp[15];
        if (Math.abs(cw4) < 1e-6) return null;
        return {
          nx: (cx4 / cw4) * 0.5 + 0.5,
          ny: 0.5 - (cy4 / cw4) * 0.5,
        };
      };
      return { scaleMin, scaleMax, invertScale, isoStep, projectPt, wingTipPx: [xP0 + wingL * 0.65, 0, 0] };
    }

    renderSubsystemCAD(design, candIdx, camYaw, camPitch, camZoom, showFairing, cutaway, selectedCompId, showHarness = true, geomMode = "mesh") {
      if (!this.supported || !design) return null;
      this.lastRenderMode = "subsystem";
      const gl = this.gl;
      const w = this.canvas.width;
      const h = this.canvas.height;
      const aspect = Math.max(0.5, w / Math.max(1, h));
      gl.viewport(0, 0, w, h);

      // Clean dark engineering CAD studio background (#0a0b10)
      gl.clearColor(0.039, 0.043, 0.059, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.useProgram(this.objProg);

      const b = design.budgets;
      const cand = design.pareto_candidates[candIdx];
      const [lx, ly, lz] = b.bus_dims_m;
      const hx = lx * 0.5, hy = ly * 0.5, hz = lz * 0.5;
      const wt = b.wall_thickness_m;
      let zMax = hz;
      cand.placements.forEach((p) => {
        const topZ = p.center_m[2] + p.dimensions_m[2] * 0.5;
        if (topZ > zMax) zMax = topZ;
      });
      const zCenter = (-hz + zMax) * 0.5;
      const totalH = zMax + hz;
      const baseDist = Math.max(lx, ly, totalH, 0.8) * 2.90 / Math.max(0.4, camZoom);
      const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const camPos = new Float32Array([baseDist * cp * sy, -baseDist * cp * cy, zCenter + baseDist * sp]);
      const fovRad = Math.PI / 4.2;
      const proj = mat4Perspective(fovRad, aspect, 0.05, 40.0);
      const view = mat4LookAt(camPos, [0, 0, zCenter], [0, 0, 1]);
      const mvp = mat4Mul(proj, view);

      const t = this.textures;
      // 1. Solar Array Wings (clean CAD navy-blue photovoltaic panels + yokes)
      const wingArea = b.solar_array_area_m2 / 2.0;
      const wingW = Math.min(1.0, Math.max(0.45, lz * 0.92));
      const wingL = Math.max(0.55, wingArea / wingW);
      const solarMat = { tex: t.solarGaAs, tint: [0.88, 0.95, 1.15], metal: 0.45, rough: 0.35, alpha: 1.0, uvScale: 2.0 };
      const frameMat = { tex: t.brushedMetal, tint: [0.62, 0.68, 0.76], metal: 0.55, rough: 0.42, alpha: 1.0, uvScale: 1.0 };
      if (showFairing) {
        const stowedH = Math.min(lz * 0.94, wingW);
        const stowedW = Math.min(ly * 0.92, 0.62);
        this.drawGeom(buildBoxGeometry([hx + 0.032, 0, 0], [0.036, stowedW, stowedH]), solarMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([-(hx + 0.032), 0, 0], [0.036, stowedW, stowedH]), solarMat, mvp, camPos);
      } else {
        const segL = wingL * 0.485;
        [1, -1].forEach((s) => {
          this.drawGeom(buildBoxGeometry([s * (hx + 0.042), 0, 0], [0.084, 0.032, 0.032]), frameMat, mvp, camPos);
          this.drawGeom(buildBoxGeometry([s * (hx + 0.08 + segL * 0.5), 0, 0], [segL, 0.014, wingW]), solarMat, mvp, camPos);
          this.drawGeom(buildBoxGeometry([s * (hx + 0.098 + segL * 1.5), 0, 0], [segL, 0.014, wingW]), solarMat, mvp, camPos);
        });
      }

      // 2. Structural Skeleton + Separation Ring + Mid-Deck
      [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([sx, sy]) => {
        this.drawGeom(buildBoxGeometry([sx * (hx - 0.010), sy * (hy - 0.010), 0], [0.020, 0.020, lz]), frameMat, mvp, camPos);
      });
      [-1, 1].forEach((sz) => {
        const zR = sz * (hz - 0.010);
        this.drawGeom(buildBoxGeometry([0, -hy + 0.010, zR], [lx, 0.016, 0.016]), frameMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([0, hy - 0.010, zR], [lx, 0.016, 0.016]), frameMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([-hx + 0.010, 0, zR], [0.016, ly, 0.016]), frameMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([hx - 0.010, 0, zR], [0.016, ly, 0.016]), frameMat, mvp, camPos);
      });
      const pafR = Math.min(lx, ly) * 0.34;
      this.drawGeom(buildRingGeometry([0, 0, -hz - 0.022], pafR * 0.84, pafR, 0.044, 24), frameMat, mvp, camPos);
      this.drawGeom(buildBoxGeometry([0, 0, -hz + wt * 0.5], [lx - 0.008, ly - 0.008, wt * 0.8]), { ...frameMat, tint: [0.46, 0.52, 0.60] }, mvp, camPos);
      if (typeof cand.mid_deck_z_m === "number") {
        this.drawGeom(buildBoxGeometry([0, 0, cand.mid_deck_z_m - 0.006], [lx - 2 * wt - 0.006, ly - 2 * wt - 0.006, 0.012]), { ...frameMat, tint: [0.56, 0.62, 0.70] }, mvp, camPos);
      }

      // 3. 3D Bundled Harnesses
      if (showHarness && cand.spatial && cand.spatial.harness && Array.isArray(cand.spatial.harness.routes)) {
        const routes = cand.spatial.harness.routes;
        const pwrR = routes.filter((r) => r.kind === "power");
        const datR = routes.filter((r) => r.kind !== "power");
        if (pwrR.length > 0) {
          const gP = buildHarnessGeometry(pwrR, 0.0045);
          if (gP.count > 0) this.drawGeom(gP, { tex: t.brushedMetal, tint: [1.15, 0.78, 0.18], metal: 0.35, rough: 0.45, alpha: 1.0, uvScale: 1.0 }, mvp, camPos);
        }
        if (datR.length > 0) {
          const gD = buildHarnessGeometry(datR, 0.0035);
          if (gD.count > 0) this.drawGeom(gD, { tex: t.brushedMetal, tint: [0.22, 0.82, 1.05], metal: 0.35, rough: 0.45, alpha: 1.0, uvScale: 1.0 }, mvp, camPos);
        }
      }

      // 4. Color-Coded Subsystem COTS Components (Full 12,000-tri OEM STL meshes or AABB envelopes!)
      const collidingIds = new Set();
      if (cand.spatial && cand.spatial.collision_pairs) {
        cand.spatial.collision_pairs.forEach((cp) => { collidingIds.add(cp.a_id); collidingIds.add(cp.b_id); });
      }
      const SUB_TINT = {
        payload: [0.24, 0.78, 1.05],
        obdh: [0.68, 0.56, 1.05],
        adcs: [1.05, 0.76, 0.22],
        adcs_sensor: [1.05, 0.88, 0.38],
        eps: [0.25, 0.90, 0.56],
        battery: [0.16, 0.82, 0.68],
        comms: [0.98, 0.44, 0.72],
        ttc: [0.95, 0.56, 0.82],
        propulsion: [1.05, 0.48, 0.26],
      };
      let meshCount = 0;
      cand.placements.forEach((p) => {
        const isCol = collidingIds.has(p.id);
        const isSel = selectedCompId === p.id;
        const tint = isCol ? [1.15, 0.22, 0.22] : (SUB_TINT[p.subsystem] || [0.75, 0.80, 0.88]);
        const mat = { tex: t.brushedMetal, tint, metal: 0.32, rough: 0.42, alpha: 1.0, uvScale: 1.0, selected: isSel };
        let geom;
        if (geomMode === "mesh" && Array.isArray(p.mesh_tris) && p.mesh_tris.length > 0) {
          meshCount += 1;
          geom = this.geomCache.get(p.mesh_tris);
          if (!geom) {
            geom = buildMeshGeometry(p.mesh_tris);
            this.geomCache.set(p.mesh_tris, geom);
          }
        } else {
          geom = buildBoxGeometry(p.center_m, p.dimensions_m);
        }
        this.drawGeom(geom, mat, mvp, camPos);
      });

      // 5. Subtle translucent glass outer panels when cutaway is active (opaque CAD gray when full-cladding)
      if (!cutaway) {
        const wallMat = { tex: t.brushedMetal, tint: [0.50, 0.56, 0.64], metal: 0.45, rough: 0.48, alpha: 1.0, uvScale: 1.2 };
        this.drawGeom(buildBoxGeometry([hx - wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), wallMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([-hx + wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), wallMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([0, -hy + wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), wallMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([0, hy - wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), wallMat, mvp, camPos);
      } else {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
        const glassMat = { tex: t.brushedMetal, tint: [0.55, 0.65, 0.78], metal: 0.2, rough: 0.3, alpha: 0.11, uvScale: 1.0 };
        this.drawGeom(buildBoxGeometry([hx - wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), glassMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([-hx + wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), glassMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([0, -hy + wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), glassMat, mvp, camPos);
        this.drawGeom(buildBoxGeometry([0, hy - wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), glassMat, mvp, camPos);
        gl.depthMask(true);
        gl.disable(gl.BLEND);
      }

      const projectPt = (pt) => {
        const x = pt[0], y = pt[1], z = pt[2];
        const cx4 = mvp[0] * x + mvp[4] * y + mvp[8] * z + mvp[12];
        const cy4 = mvp[1] * x + mvp[5] * y + mvp[9] * z + mvp[13];
        const cw4 = mvp[3] * x + mvp[7] * y + mvp[11] * z + mvp[15];
        if (Math.abs(cw4) < 1e-6) return null;
        return { nx: (cx4 / cw4) * 0.5 + 0.5, ny: 0.5 - (cy4 / cw4) * 0.5 };
      };
      return { projectPt, meshCount };
    }

    pickComponentMaterial(p, isSelected) {
      const t = this.textures;
      const id = (p.id || "").toUpperCase();
      if (id.includes("REENTRY")) {
        return { tex: t.carbonPica, tint: [1.08, 1.04, 1.0], metal: 0.25, rough: 0.58, alpha: 1.0, uvScale: 1.6, selected: isSelected };
      }
      if (id.includes("SPACEPHARMA") || id.includes("BIO")) {
        return { tex: t.brushedMetal, tint: [0.85, 0.96, 1.05], metal: 0.72, rough: 0.28, alpha: 1.0, uvScale: 1.2, selected: isSelected };
      }
      if (p.subsystem === "payload") {
        return { tex: t.opticsGlass, tint: [0.92, 0.98, 1.05], metal: 0.65, rough: 0.22, alpha: 1.0, uvScale: 1.4, selected: isSelected };
      }
      if (p.subsystem === "adcs") {
        return { tex: t.brushedMetal, tint: [0.98, 0.88, 0.68], metal: 0.85, rough: 0.25, alpha: 1.0, uvScale: 1.3, selected: isSelected };
      }
      if (p.subsystem === "adcs_sensor") {
        return { tex: t.carbonPica, tint: [0.95, 0.98, 1.05], metal: 0.45, rough: 0.35, alpha: 1.0, uvScale: 1.4, selected: isSelected };
      }
      if (p.subsystem === "battery" || p.subsystem === "eps") {
        return { tex: t.brushedMetal, tint: [0.78, 0.92, 0.86], metal: 0.78, rough: 0.30, alpha: 1.0, uvScale: 1.2, selected: isSelected };
      }
      if (p.subsystem === "propulsion") {
        return { tex: t.brushedMetal, tint: [0.95, 0.78, 0.62], metal: 0.88, rough: 0.26, alpha: 1.0, uvScale: 1.2, selected: isSelected };
      }
      if (p.subsystem === "comms" || p.subsystem === "ttc") {
        return { tex: t.mliGold, tint: [1.0, 0.95, 0.85], metal: 0.82, rough: 0.32, alpha: 1.0, uvScale: 1.0, selected: isSelected };
      }
      return { tex: t.brushedMetal, tint: [0.86, 0.88, 0.98], metal: 0.75, rough: 0.32, alpha: 1.0, uvScale: 1.2, selected: isSelected };
    }

    renderOrbitGlobe(camYaw, camPitch, globeRadiusPx) {
      if (!this.supported) return false;
      this.lastRenderMode = "orbit";
      this.lastOrbitArgs = [camYaw, camPitch, globeRadiusPx];
      const gl = this.gl;
      const w = this.canvas.width;
      const h = this.canvas.height;
      gl.viewport(0, 0, w, h);
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.useProgram(this.orbitProg);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.skyBuf);
      gl.enableVertexAttribArray(this.orbitLoc.aPos);
      gl.vertexAttribPointer(this.orbitLoc.aPos, 2, gl.FLOAT, false, 0, 0);
      gl.uniform2f(this.orbitLoc.uViewport, w, h);
      gl.uniform1f(this.orbitLoc.uGlobeRadiusPx, globeRadiusPx);
      gl.uniform1f(this.orbitLoc.uYaw, camYaw);
      gl.uniform1f(this.orbitLoc.uPitch, camPitch);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.day);
      gl.uniform1i(this.orbitLoc.uEarthTex, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.clouds);
      gl.uniform1i(this.orbitLoc.uCloudTex, 1);
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.night);
      gl.uniform1i(this.orbitLoc.uNightTex, 2);
      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.spec);
      gl.uniform1i(this.orbitLoc.uSpecTex, 3);
      gl.uniform1f(this.orbitLoc.uEarthReady, this.earthFlags.day ? 1.0 : 0.0);
      gl.uniform1f(this.orbitLoc.uCloudsReady, this.earthFlags.clouds ? 1.0 : 0.0);
      gl.uniform1f(this.orbitLoc.uNightReady, this.earthFlags.night ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      return true;
    }

    renderStandbyEarth(camYaw, camPitch) {
      if (!this.supported) return;
      const gl = this.gl;
      const w = this.canvas.width;
      const h = this.canvas.height;
      const aspect = Math.max(0.5, w / Math.max(1, h));
      gl.viewport(0, 0, w, h);

      const baseDist = 2.6;
      const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const camPos = new Float32Array([baseDist * cp * sy, -baseDist * cp * cy, baseDist * sp]);
      const fovRad = Math.PI / 4.2;
      const view = mat4LookAt(camPos, [0, 0, 0], [0, 0, 1]);
      const camRight = new Float32Array([view[0], view[4], view[8]]);
      const camUp = new Float32Array([view[1], view[5], view[9]]);
      const camFwd = new Float32Array([-view[2], -view[6], -view[10]]);

      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.useProgram(this.skyProg);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.skyBuf);
      gl.enableVertexAttribArray(this.skyLoc.aPos);
      gl.vertexAttribPointer(this.skyLoc.aPos, 2, gl.FLOAT, false, 0, 0);
      gl.uniform2f(this.skyLoc.uCam, camYaw, camPitch);
      gl.uniform1f(this.skyLoc.uAspect, aspect);
      gl.uniform1f(this.skyLoc.uFovTan, Math.tan(fovRad * 0.5));
      gl.uniform3fv(this.skyLoc.uCamFwd, camFwd);
      gl.uniform3fv(this.skyLoc.uCamRight, camRight);
      gl.uniform3fv(this.skyLoc.uCamUp, camUp);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.day);
      gl.uniform1i(this.skyLoc.uEarthTex, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.clouds);
      gl.uniform1i(this.skyLoc.uCloudTex, 1);
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.night);
      gl.uniform1i(this.skyLoc.uNightTex, 2);
      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.spec);
      gl.uniform1i(this.skyLoc.uSpecTex, 3);
      gl.uniform1f(this.skyLoc.uEarthReady, this.earthFlags.day ? 1.0 : 0.0);
      gl.uniform1f(this.skyLoc.uCloudsReady, this.earthFlags.clouds ? 1.0 : 0.0);
      gl.uniform1f(this.skyLoc.uNightReady, this.earthFlags.night ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    render(design, candIdx, camYaw, camPitch, camZoom, showFairing, cutaway, selectedCompId, showHarness = true, assemblyProgress = 1.0) {
      if (!this.supported || !design) return;
      this.lastRenderMode = "pbr";
      this.lastRenderArgs = [design, candIdx, camYaw, camPitch, camZoom, showFairing, cutaway, selectedCompId, showHarness, assemblyProgress];
      const ap = Math.max(0, Math.min(1, typeof assemblyProgress === "number" ? assemblyProgress : 1.0));
      const isAssembling = ap < 0.999;
      const frameT = isAssembling ? easeOutCubic(ap / 0.28) : 1.0;
      const frameDz = (1.0 - frameT) * -0.45;
      const gl = this.gl;
      const w = this.canvas.width;
      const h = this.canvas.height;
      const aspect = Math.max(0.5, w / Math.max(1, h));
      gl.viewport(0, 0, w, h);

      // 1. Setup 3D Orbital Camera & Orthonormal Basis (shared identically by NASA Earth Ray-Tracer & Spacecraft!)
      const b = design.budgets;
      const cand = design.pareto_candidates[candIdx];
      const [lx, ly, lz] = b.bus_dims_m;
      let zMax = lz * 0.5;
      cand.placements.forEach((p) => {
        const topZ = p.center_m[2] + p.dimensions_m[2] * 0.5;
        if (topZ > zMax) zMax = topZ;
      });
      const zCenter = (-lz * 0.5 + zMax) * 0.5;
      const totalH = zMax + lz * 0.5;
      const baseDist = Math.max(lx, ly, totalH, 0.8) * 2.90 / Math.max(0.4, camZoom);
      const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const camPos = new Float32Array([
        baseDist * cp * sy,
        -baseDist * cp * cy,
        zCenter + baseDist * sp,
      ]);
      const fovRad = Math.PI / 4.2;
      const proj = mat4Perspective(fovRad, aspect, 0.05, 40.0);
      const view = mat4LookAt(camPos, [0, 0, zCenter], [0, 0, 1]);
      const mvp = mat4Mul(proj, view);

      // Extract exact camera basis vectors from view matrix rows (column-major)
      const camRight = new Float32Array([view[0], view[4], view[8]]);
      const camUp = new Float32Array([view[1], view[5], view[9]]);
      const camFwd = new Float32Array([-view[2], -view[6], -view[10]]);

      // 2. Draw Real 3D Ray-Traced NASA Blue Marble Earth + Clouds + Ocean Sun Glint + Rayleigh Limb
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.useProgram(this.skyProg);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.skyBuf);
      gl.enableVertexAttribArray(this.skyLoc.aPos);
      gl.vertexAttribPointer(this.skyLoc.aPos, 2, gl.FLOAT, false, 0, 0);
      gl.uniform2f(this.skyLoc.uCam, camYaw, camPitch);
      gl.uniform1f(this.skyLoc.uAspect, aspect);
      gl.uniform1f(this.skyLoc.uFovTan, Math.tan(fovRad * 0.5));
      gl.uniform3fv(this.skyLoc.uCamFwd, camFwd);
      gl.uniform3fv(this.skyLoc.uCamRight, camRight);
      gl.uniform3fv(this.skyLoc.uCamUp, camUp);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.day);
      gl.uniform1i(this.skyLoc.uEarthTex, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.clouds);
      gl.uniform1i(this.skyLoc.uCloudTex, 1);
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.night);
      gl.uniform1i(this.skyLoc.uNightTex, 2);
      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, this.earthTextures.spec);
      gl.uniform1i(this.skyLoc.uSpecTex, 3);
      gl.uniform1f(this.skyLoc.uEarthReady, this.earthFlags.day ? 1.0 : 0.0);
      gl.uniform1f(this.skyLoc.uCloudsReady, this.earthFlags.clouds ? 1.0 : 0.0);
      gl.uniform1f(this.skyLoc.uNightReady, this.earthFlags.night ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLES, 0, 6);

      gl.enable(gl.DEPTH_TEST);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.useProgram(this.objProg);

      const t = this.textures;
      const wt = b.wall_thickness_m;
      const mvpBus = isAssembling ? mat4Mul(mvp, mat4Translate(0, 0, frameDz)) : mvp;

      // 3. Draw Solar Array Wings (Real GaAs Photovoltaic Texture + Animated Accordion Hinge Deployment!)
      const wingArea = b.solar_array_area_m2 / 2.0;
      const wingW = Math.min(1.0, Math.max(0.45, lz * 0.92));
      const wingL = Math.max(0.55, wingArea / wingW);
      const solarMat = { tex: t.solarGaAs, tint: [1.05, 1.08, 1.15], metal: 0.72, rough: 0.22, alpha: 1.0, uvScale: 2.0 };
      const yokeMat = { tex: t.brushedMetal, tint: [0.85, 0.90, 0.95], metal: 0.85, rough: 0.30, alpha: 1.0, uvScale: 1.0 };

      const wingAppear = !isAssembling || ap >= 0.56;
      const wingDeployT = isAssembling ? easeInOutCubic((ap - 0.62) / 0.34) : 1.0;
      if (wingAppear) {
        if (showFairing) {
          const stowedH = Math.min(lz * 0.94, wingW);
          const stowedW = Math.min(ly * 0.92, 0.62);
          this.drawGeom(buildBoxGeometry([lx / 2 + 0.032, 0, 0], [0.036, stowedW, stowedH]), solarMat, mvpBus, camPos);
          this.drawGeom(buildBoxGeometry([-(lx / 2 + 0.032), 0, 0], [0.036, stowedW, stowedH]), solarMat, mvpBus, camPos);
        } else {
          const segL = wingL * 0.485;
          [1, -1].forEach((s) => {
            const rootPivotX = s * (lx / 2 + 0.055);
            const innerAngle = isAssembling ? (s * Math.PI * 0.49 * (1.0 - wingDeployT)) : 0.0;
            const mvpInner = isAssembling ? mat4Mul(mvpBus, mat4RotateAroundZPivot(rootPivotX, 0, innerAngle)) : mvpBus;
            this.drawGeom(buildBoxGeometry([s * (lx / 2 + 0.042), 0, 0], [0.084, 0.034, 0.034]), yokeMat, mvpBus, camPos);
            this.drawGeom(buildBoxGeometry([s * (lx / 2 + 0.08 + segL * 0.5), 0, 0], [segL, 0.016, wingW]), solarMat, mvpInner, camPos);
            const midPivotX = s * (lx / 2 + 0.089 + segL);
            const outerFoldAngle = isAssembling ? (-s * Math.PI * 0.94 * (1.0 - wingDeployT)) : 0.0;
            const mvpOuter = isAssembling ? mat4Mul(mvpInner, mat4RotateAroundZPivot(midPivotX, 0, outerFoldAngle)) : mvpBus;
            this.drawGeom(buildBoxGeometry([s * (lx / 2 + 0.098 + segL * 1.5), 0, 0], [segL, 0.016, wingW]), solarMat, mvpOuter, camPos);
          });
        }
      }

      // 4. Draw Structural Spacecraft Load-Bearing Skeleton (Corner Longerons + Edge Frame + Launch Adapter Ring)
      const frameMat = { tex: t.brushedMetal, tint: [0.74, 0.80, 0.86], metal: 0.88, rough: 0.28, alpha: 1.0, uvScale: 1.0 };
      const ringMat = { tex: t.brushedMetal, tint: [0.84, 0.88, 0.92], metal: 0.92, rough: 0.22, alpha: 1.0, uvScale: 1.4 };
      // 4 corner longerons
      [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([sx, sy]) => {
        this.drawGeom(buildBoxGeometry([sx * (lx * 0.5 - 0.011), sy * (ly * 0.5 - 0.011), 0], [0.022, 0.022, lz]), frameMat, mvpBus, camPos);
      });
      // Top & bottom perimeter frame rails
      [-1, 1].forEach((sz) => {
        const zRail = sz * (lz * 0.5 - 0.010);
        this.drawGeom(buildBoxGeometry([0, -ly * 0.5 + 0.010, zRail], [lx, 0.018, 0.018]), frameMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([0, ly * 0.5 - 0.010, zRail], [lx, 0.018, 0.018]), frameMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([-lx * 0.5 + 0.010, 0, zRail], [0.018, ly, 0.018]), frameMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([lx * 0.5 - 0.010, 0, zRail], [0.018, ly, 0.018]), frameMat, mvpBus, camPos);
      });

      // 4a. Bottom Launch Vehicle Separation Ring (PAF / Lightband Interface Ring underneath -Z deck)
      const pafR = Math.min(lx, ly) * 0.34;
      this.drawGeom(buildRingGeometry([0, 0, -lz * 0.5 - 0.022], pafR * 0.84, pafR, 0.044, 24), ringMat, mvpBus, camPos);
      this.drawGeom(buildRingGeometry([0, 0, -lz * 0.5 - 0.042], pafR * 0.82, pafR * 1.07, 0.010, 24), ringMat, mvpBus, camPos);

      // 4b. Exact Single-Source-of-Truth Solid Aluminum Honeycomb Mid-Avionics Deck (cand.mid_deck_z_m)
      if (typeof cand.mid_deck_z_m === "number") {
        const zm = cand.mid_deck_z_m;
        const deckMat = { tex: t.brushedMetal, tint: [0.66, 0.72, 0.78], metal: 0.80, rough: 0.32, alpha: 1.0, uvScale: 1.8 };
        const railMat = { tex: t.brushedMetal, tint: [0.80, 0.85, 0.90], metal: 0.90, rough: 0.24, alpha: 1.0, uvScale: 1.2 };
        // Main 12 mm aluminum honeycomb equipment plate
        this.drawGeom(buildBoxGeometry([0, 0, zm], [lx - 2.1 * wt, ly - 2.1 * wt, 0.012]), deckMat, mvpBus, camPos);
        // Perimeter edge C-channel stiffening rails on mid-deck
        this.drawGeom(buildBoxGeometry([0, -ly * 0.5 + wt + 0.008, zm], [lx - 2 * wt, 0.014, 0.018]), railMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([0, ly * 0.5 - wt - 0.008, zm], [lx - 2 * wt, 0.014, 0.018]), railMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([-lx * 0.5 + wt + 0.008, 0, zm], [0.014, ly - 2 * wt, 0.018]), railMat, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([lx * 0.5 - wt - 0.008, 0, zm], [0.014, ly - 2 * wt, 0.018]), railMat, mvpBus, camPos);
        // 4 mid-edge vertical shear stiffener struts transferring load from mid-deck to bottom deck
        const postH = Math.max(0.04, zm - (-lz * 0.5 + wt));
        const postZ = -lz * 0.5 + wt + postH * 0.5;
        [[0, -ly * 0.5 + wt + 0.008], [0, ly * 0.5 - wt - 0.008], [-lx * 0.5 + wt + 0.008, 0], [lx * 0.5 - wt - 0.008, 0]].forEach(([px, py]) => {
          this.drawGeom(buildBoxGeometry([px, py, postZ], [0.014, 0.014, postH]), railMat, mvpBus, camPos);
        });
      }

      // 4c. Circular Titanium Separation Clampband Adapter Ring beneath any +Z_EXTERNAL re-entry capsule
      cand.placements.forEach((p) => {
        if (p.mount_face === "+Z_EXTERNAL") {
          const rOuter = Math.min(lx, ly, p.dimensions_m[0], p.dimensions_m[1]) * 0.40;
          this.drawGeom(buildRingGeometry([p.center_m[0], p.center_m[1], lz * 0.5 + 0.007], rOuter * 0.84, rOuter, 0.018, 24), ringMat, mvpBus, camPos);
        }
      });

      // 4d. Real 3D Bundled Aerospace Wiring Harness (appears smoothly once components seat)
      if (showHarness && (!isAssembling || ap >= 0.56) && cand.spatial && cand.spatial.harness && Array.isArray(cand.spatial.harness.routes)) {
        const routes = cand.spatial.harness.routes;
        const pwrRoutes = routes.filter((r) => r.kind === "power");
        const dataRoutes = routes.filter((r) => r.kind !== "power");
        if (pwrRoutes.length > 0) {
          let gPwr = this.geomCache.get(pwrRoutes);
          if (!gPwr) {
            gPwr = buildHarnessGeometry(pwrRoutes, 0.0045);
          }
          if (gPwr.count > 0) {
            const pwrMat = { tex: t.mliGold, tint: [1.10, 0.72, 0.25], metal: 0.65, rough: 0.38, alpha: 1.0, uvScale: 1.0 };
            this.drawGeom(gPwr, pwrMat, mvpBus, camPos);
          }
        }
        if (dataRoutes.length > 0) {
          const gData = buildHarnessGeometry(dataRoutes, 0.0035);
          if (gData.count > 0) {
            const dataMat = { tex: t.brushedMetal, tint: [0.45, 0.82, 1.05], metal: 0.72, rough: 0.34, alpha: 1.0, uvScale: 1.0 };
            this.drawGeom(gData, dataMat, mvpBus, camPos);
          }
        }
      }

      // 5. Draw Real 3D STL Hardware Meshes (Staggered COTS Precision Drop-In Assembly!)
      const nComp = Math.max(1, cand.placements.length);
      cand.placements.forEach((p, idx) => {
        let mvpComp = mvpBus;
        if (isAssembling) {
          const cStart = 0.20 + (idx / nComp) * 0.34;
          const cDur = 0.16;
          if (ap < cStart) return;
          const ct = easeOutCubic((ap - cStart) / cDur);
          const rem = 1.0 - ct;
          // Payload descends cleanly from +Z top; internal units slide radially/front-inward into their exact deck slots
          const isPayload = p.subsystem === "payload" || p.mount_face === "+Z_EXTERNAL";
          const dx = isPayload ? 0 : (p.center_m[0] >= 0 ? 0.30 : -0.30) * rem;
          const dy = isPayload ? 0 : -0.26 * rem;
          const dz = isPayload ? 0.48 * rem : 0.18 * rem;
          mvpComp = mat4Mul(mvpBus, mat4Translate(dx, dy, dz));
        }
        const isSel = selectedCompId === p.id;
        const mat = this.pickComponentMaterial(p, isSel);
        let geom;
        if (Array.isArray(p.mesh_tris) && p.mesh_tris.length > 0) {
          geom = this.geomCache.get(p.mesh_tris);
          if (!geom) {
            geom = buildMeshGeometry(p.mesh_tris);
            this.geomCache.set(p.mesh_tris, geom);
          }
        } else {
          geom = buildBoxGeometry(p.center_m, p.dimensions_m);
        }
        this.drawGeom(geom, mat, mvpComp, camPos);
      });

      // 6. Draw Exterior Spacecraft Cladding (Gold Kapton MLI + OSR White Radiator Decks)
      const mliMat = { tex: t.mliGold, tint: [1.05, 0.98, 0.88], metal: 0.86, rough: 0.30, alpha: 1.0, uvScale: 1.5 };
      const osrMat = { tex: t.osrRadiator, tint: [0.98, 1.0, 1.04], metal: 0.45, rough: 0.24, alpha: 1.0, uvScale: 1.8 };

      // Bottom (-Z) inner aluminum baseplate + outer Gold MLI deck, Rear (+Y) OSR radiator panel
      const basePlateMat = { tex: t.brushedMetal, tint: [0.64, 0.70, 0.76], metal: 0.78, rough: 0.34, alpha: 1.0, uvScale: 1.8 };
      this.drawGeom(buildBoxGeometry([0, 0, -lz * 0.5 + wt * 0.55], [lx - 0.008, ly - 0.008, wt * 0.6]), basePlateMat, mvpBus, camPos);
      this.drawGeom(buildBoxGeometry([0, 0, -lz * 0.5 + wt * 0.15], [lx, ly, wt * 0.3]), mliMat, mvpBus, camPos);
      if (!isAssembling || ap >= 0.45) {
        this.drawGeom(buildBoxGeometry([0, ly * 0.5 - wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), osrMat, mvpBus, camPos);
      }
      // Top (+Z) deck sits cleanly beneath any externally mounted +Z_EXTERNAL re-entry capsule
      const hasExtTop = cand.placements.some((p) => p.mount_face === "+Z_EXTERNAL");
      if ((hasExtTop || !cutaway) && (!isAssembling || ap >= 0.68)) {
        this.drawGeom(buildBoxGeometry([0, 0, lz * 0.5 - wt * 0.45], [lx, ly, wt * 0.8]), mliMat, mvpBus, camPos);
      }

      const cladT = isAssembling ? easeOutCubic((ap - 0.66) / 0.28) : 1.0;
      if (!cutaway) {
        if (cladT > 0.05) {
          this.drawGeom(buildBoxGeometry([lx * 0.5 - wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), osrMat, mvpBus, camPos);
          this.drawGeom(buildBoxGeometry([-lx * 0.5 + wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), osrMat, mvpBus, camPos);
          this.drawGeom(buildBoxGeometry([0, -ly * 0.5 + wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), mliMat, mvpBus, camPos);
        }
      } else if (cladT > 0.02) {
        // Cutaway Inspection Mode: Ultra-clean subtle glass cladding fading in smoothly
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
        const osrGlass = { ...osrMat, alpha: 0.14 * cladT };
        const mliGlass = { ...mliMat, alpha: 0.13 * cladT };
        this.drawGeom(buildBoxGeometry([lx * 0.5 - wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), osrGlass, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([-lx * 0.5 + wt * 0.45, 0, 0], [wt * 0.8, ly, lz - 2 * wt]), osrGlass, mvpBus, camPos);
        this.drawGeom(buildBoxGeometry([0, -ly * 0.5 + wt * 0.45, 0], [lx - 2 * wt, wt * 0.8, lz - 2 * wt]), mliGlass, mvpBus, camPos);
        if (!hasExtTop) {
          this.drawGeom(buildBoxGeometry([0, 0, lz * 0.5 - wt * 0.45], [lx, ly, wt * 0.8]), mliGlass, mvpBus, camPos);
        }
        gl.depthMask(true);
        gl.disable(gl.BLEND);
      }

      // Holographic cyan CAD scan-ring sweeping vertically across the spacecraft during early assembly!
      if (isAssembling && ap < 0.72) {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
        const scanU = Math.min(1.0, ap / 0.72);
        const scanZ = -lz * 0.52 + scanU * (lz * 1.15);
        const scanR = Math.hypot(lx, ly) * 0.62;
        const scanAlpha = Math.sin(scanU * Math.PI) * 0.55;
        const scanMat = { tex: t.brushedMetal, tint: [0.22, 0.76, 1.35], metal: 0.2, rough: 0.1, alpha: scanAlpha, uvScale: 1.0 };
        this.drawGeom(buildRingGeometry([0, 0, scanZ], scanR * 0.94, scanR, 0.014, 40), scanMat, mvpBus, camPos);
        gl.depthMask(true);
        gl.disable(gl.BLEND);
      }
    }
  }

  window.SatellitePBRRenderer = SatellitePBRRenderer;
})();
