import { Bookmark, BookOpen, CircleCheck, Folder } from "lucide-react";

/** 文件夹导航图标与阅读状态标签的外观配置。 */
export const READING_STATES = {
  want_to_read: { label: "想读", icon: Bookmark, tone: "bg-primary" },
  reading: { label: "在读", icon: BookOpen, tone: "bg-[#a16207]" },
  read: { label: "已读", icon: CircleCheck, tone: "bg-[#15803d]" },
};

export const CUSTOM_FOLDER_ICON = Folder;
