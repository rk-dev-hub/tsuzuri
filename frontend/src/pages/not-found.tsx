import { Compass } from "lucide-react";
import { Link } from "react-router";
import { Button, Empty } from "@/components/ui";

export function NotFoundPage() {
  return (
    <div className="card mx-auto mt-10 max-w-lg">
      <Empty icon={<Compass className="size-5" />} title="ページが見つかりません">
        <p>URL が間違っているか、表示する権限がありません。</p>
        <Link to="/" className="mt-4 inline-block">
          <Button variant="primary">ホームへ戻る</Button>
        </Link>
      </Empty>
    </div>
  );
}
