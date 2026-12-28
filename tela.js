// Mostra a janela de login, que roda dentro do contêiner.
import RFB from '/novnc/core/rfb.js';

const estado = document.getElementById('estado'), texto = document.getElementById('texto');
let rfb;
function ligar() {
  rfb = new RFB(document.getElementById('tela'), (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/tela/ws');
  rfb.scaleViewport = true;
  rfb.addEventListener('connect', () => { estado.textContent = 'Se a tela estiver preta, clique em Entrar em um tracker, no painel.'; });
  rfb.addEventListener('disconnect', () => { estado.textContent = 'Desconectado. Tentando de novo…'; setTimeout(ligar, 3000); });
}
ligar();

// Digita letra por letra: funciona com senha de qualquer gerenciador, sem depender da área de transferência.
document.getElementById('colar').addEventListener('submit', async e => {
  e.preventDefault();
  for (const c of texto.value) {
    const n = c.codePointAt(0);
    rfb.sendKey(n < 0x100 ? n : 0x01000000 | n, null);
    await new Promise(r => setTimeout(r, 25));
  }
  texto.value = '';
  rfb.focus();
});
