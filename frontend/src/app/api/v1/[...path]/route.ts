import { forward } from "@/lib/forward";

async function handle(request: Request, context: RouteContext<"/api/v1/[...path]">) {
  return forward(request, (await context.params).path);
}

export { handle as DELETE, handle as GET, handle as PATCH, handle as POST };
