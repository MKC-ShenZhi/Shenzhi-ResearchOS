import { BookOpen, Bot, Brain, Code, FlaskConical, Folder, GraduationCap, Image, Lightbulb, Microscope } from "lucide-react";

export const FOLDER_ICONS = [
  { key: "folder", label: "文件夹", icon: Folder },
  { key: "book-open", label: "书本", icon: BookOpen },
  { key: "brain", label: "大脑", icon: Brain },
  { key: "flask-conical", label: "烧瓶", icon: FlaskConical },
  { key: "bot", label: "机器人", icon: Bot },
  { key: "image", label: "图片", icon: Image },
  { key: "code", label: "代码", icon: Code },
  { key: "microscope", label: "显微镜", icon: Microscope },
  { key: "lightbulb", label: "灯泡", icon: Lightbulb },
  { key: "graduation-cap", label: "学位帽", icon: GraduationCap },
] as const;

export const FOLDER_COLORS = [
  { key: "blue", label: "蓝色", color: "#528db9" },
  { key: "purple", label: "紫色", color: "#9575b7" },
  { key: "green", label: "绿色", color: "#5d9982" },
  { key: "orange", label: "橙色", color: "#cb934b" },
  { key: "pink", label: "粉色", color: "#bf7f9a" },
  { key: "red", label: "红色", color: "#c57373" },
  { key: "teal", label: "青色", color: "#599c9d" },
  { key: "gray", label: "中性灰", color: "#83909f" },
] as const;

export type FolderIconKey = (typeof FOLDER_ICONS)[number]["key"];
export type FolderColorKey = (typeof FOLDER_COLORS)[number]["key"];

export function getFolderAppearance(iconKey?: string | null, colorKey?: string | null) {
  const icon = FOLDER_ICONS.find((preset) => preset.key === iconKey) ?? FOLDER_ICONS[0];
  const color = FOLDER_COLORS.find((preset) => preset.key === colorKey) ?? FOLDER_COLORS[7];
  return { icon: icon.icon, iconKey: icon.key, iconLabel: icon.label, color: color.color, colorKey: color.key, colorLabel: color.label };
}
