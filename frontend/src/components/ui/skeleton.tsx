import { cn } from "@/lib/utils"

// animate-pulse は Tailwind コアのユーティリティ（tailwindcss-animate は未導入なので使わない）
function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("animate-pulse rounded bg-gray-200", className)} {...props} />
}

export { Skeleton }
