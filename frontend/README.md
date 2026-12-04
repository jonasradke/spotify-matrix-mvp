# Web UI

React + Tailwind + shadcn/ui. The Pi never builds anything: the build output in
`../matrixd/web/dist` is committed and served as-is.

```
npm install
npm run dev     # needs `python -m matrixd --emulator` on :8080
npm run build   # writes ../matrixd/web/dist – commit it
```
