'use strict';
const f = document.getElementById('ficha'), senha = document.getElementById('senha'), nota = document.getElementById('recado-entrar');
f.addEventListener('submit', async e => {
  e.preventDefault();
  nota.textContent = '';
  try {
    const r = await fetch('/entrar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({senha: senha.value})});
    const d = await r.json();
    if (d.ok) return location.reload();
    nota.textContent = d.error || 'Não consegui entrar.';
  } catch { nota.textContent = 'Sem contato com o painel. Tente de novo.'; }
  senha.select();
});
