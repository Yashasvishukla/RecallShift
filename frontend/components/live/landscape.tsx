import { useId } from "react";

// The two illustrations scale with the picker. All labels are live HTML.
export function Landscape({ right = false }: { right?: boolean }) {
  const id = useId().replaceAll(":", "");
  const sky = right ? ["#d9dcfc", "#ffe8d7"] : ["#bbe6e0", "#fff6cf"];
  const layers = right
    ? ["#bbb9ea", "#9f9ce0", "#7875c3", "#5654a5", "#363772"]
    : ["#97cfc1", "#67b5a6", "#379286", "#176c66", "#074947"];
  const tree =
    "M0 0l-2 7 1 -1 -3 6 2 -1 -4 7 3 -1 -5 8 7 -2 0 4h2v-4l7 2 -5 -8 3 1 -4 -7 2 1 -3 -6 1 1Z";
  return (
    <svg
      aria-hidden="true"
      className="landscape"
      viewBox="0 0 540 190"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id={id + "sky"} x2="0" y2="1">
          <stop stopColor={sky[0]} />
          <stop offset=".69" stopColor={sky[1]} />
        </linearGradient>
        <linearGradient id={id + "veil"}>
          <stop stopColor={right ? "#efeeff" : "#e1f6f0"} />
          <stop
            offset=".33"
            stopColor={right ? "#efeeff" : "#e1f6f0"}
            stopOpacity=".92"
          />
          <stop offset=".73" stopColor={sky[1]} stopOpacity="0" />
        </linearGradient>
        <radialGradient id={id + "light"}>
          <stop stopColor="#fff5ce" />
          <stop offset="1" stopColor="#fff2cb" stopOpacity="0" />
        </radialGradient>
        <path id={id + "pine"} d={tree} />
      </defs>
      <path fill={"url(#" + id + "sky)"} d="M0 0H540V190H0Z" />
      <circle
        cx={right ? 382 : 406}
        cy="78"
        r="92"
        fill={"url(#" + id + "light)"}
      />
      <circle cx={right ? 382 : 406} cy="78" r="29" fill="#fffbe5" />
      <path
        d="M250 66q19 -5 36 -2q24 -9 46 0l27 2M405 46l24 -2q18 -8 33 0l26 2M322 88q31 -5 65 0"
        fill="#fff"
        opacity=".55"
      />
      <path
        fill={layers[0]}
        d={
          right
            ? "M0 140L286 107 322 77 338 85 351 81 389 110 436 65 447 70 487 30 498 44 505 43 540 74V190H0Z"
            : "M0 130Q170 130 262 99T385 95Q414 103 448 78T540 52V190H0Z"
        }
      />
      {right && (
        <path
          fill="#fff6ec"
          opacity=".78"
          d="M443 74l44 -44 11 14 7 -1 18 17 -20 -10 -7 4 -8 -11 -9 15 -2 -5 -14 12 4 -9Z"
        />
      )}
      <path
        fill={layers[1]}
        d={
          right
            ? "M0 155L320 99 353 124 397 93 417 102 472 68 510 96 540 77V190H0Z"
            : "M0 150Q222 121 299 99C357 81 388 129 441 109S504 64 540 74V190H0Z"
        }
      />
      <path
        fill={layers[2]}
        d={
          right
            ? "M0 160Q200 136 266 109L380 147 439 112 448 114 540 66V190H0Z"
            : "M0 165Q231 140 298 121C372 100 398 158 491 103L540 85V190H0Z"
        }
      />
      <path
        fill={layers[3]}
        d="M0 190Q167 138 274 146C325 155 366 164 425 151Q481 143 540 85V190Z"
      />
      {[0, 1].map((layer) => (
        <g key={layer} fill={layers[3 + layer]}>
          {Array.from({ length: layer ? 31 : 54 }, (_, i) => {
            const x = layer ? 338 + i * 7 : 246 + i * 5.7;
            const y = layer
              ? 197 - 61 * Math.pow((x - 338) / 209, 2)
              : 146 +
                13 * Math.sin((x - 260) / 61) -
                42 * Math.pow((x - 246) / 302, 6);
            const h =
              (layer ? 10 : 5) +
              (1 + Math.sin(i * 131)) * (layer ? 9 : 4) +
              (x > 468 && layer
                ? (x - 468) * (0.53 + 0.4 * Math.cos(i * 13))
                : 0);
            return (
              <use
                key={i}
                href={"#" + id + "pine"}
                transform={
                  "translate(" +
                  x +
                  " " +
                  (y - h) +
                  ") scale(" +
                  h / 35 +
                  " " +
                  h / 24 +
                  ")"
                }
              />
            );
          })}
        </g>
      ))}
      <path fill={layers[4]} d="M228 190Q425 198 490 160L540 136V190Z" />
      <path
        d="M324 45q6 -1 9 4q2 -6 9 -6M348 32q4 0 6 3q2 -4 6 -4M352 53q4 0 6 3q2 -4 6 -4"
        fill="none"
        stroke={layers[4]}
        strokeLinecap="round"
        strokeWidth="1.65"
      />
      <path fill={"url(#" + id + "veil)"} d="M0 0H540V190H0Z" />
    </svg>
  );
}
