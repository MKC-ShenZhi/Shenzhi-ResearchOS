import type { AnnotationColor } from "@/clients/backend/paper-annotations";

export const highlightColors: { value: AnnotationColor; label: string; swatch: string; overlay: string }[] = [
  { value: "yellow", label: "黄色", swatch: "#FFF2A8", overlay: "rgb(255 214 102 / 0.24)" },
  { value: "green", label: "绿色", swatch: "#CDECCF", overlay: "rgb(74 222 128 / 0.22)" },
  { value: "blue", label: "蓝色", swatch: "#CFE2FF", overlay: "rgb(96 165 250 / 0.22)" },
  { value: "pink", label: "粉色", swatch: "#F8D5E4", overlay: "rgb(244 114 182 / 0.22)" },
  { value: "purple", label: "紫色", swatch: "#E5D8FA", overlay: "rgb(192 132 252 / 0.22)" },
];

export const highlightColor = (value: AnnotationColor) => highlightColors.find((color) => color.value === value) ?? highlightColors[0];
