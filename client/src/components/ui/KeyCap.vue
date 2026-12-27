<template>
  <kbd class="keycap"><slot /></kbd>
</template>

<style scoped>
.keycap {
  display: inline-block;
  padding: 0 5px;
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  font-family: var(--font-body);
  font-size: 12px;
  color: var(--color-muted);
}
</style>
