/* Celebration confetti animation — pure CSS/JS, no dependencies */
(function () {
    const COLORS = ['#6C3EFF', '#00D4AA', '#FF6B35', '#FFD700', '#8A2BE2', '#FF69B4'];

    function fireConfetti(duration) {
        duration = duration || 3000;
        const container = document.createElement('div');
        container.className = 'confetti-container';
        document.body.appendChild(container);

        const particleCount = 120;
        for (let i = 0; i < particleCount; i++) {
            const p = document.createElement('div');
            p.className = 'confetti-piece';
            p.style.left = Math.random() * 100 + 'vw';
            p.style.top = (-10 - Math.random() * 20) + 'vh';
            p.style.background = COLORS[Math.floor(Math.random() * COLORS.length)];
            p.style.animationDuration = (2.2 + Math.random() * 2.2) + 's';
            p.style.animationDelay = (Math.random() * 0.8) + 's';
            const size = 6 + Math.random() * 6;
            p.style.width = size + 'px';
            p.style.height = size + 'px';
            if (Math.random() > 0.5) {
                p.style.borderRadius = '50%';
            }
            p.style.transform = 'rotate(' + Math.random() * 360 + 'deg)';
            container.appendChild(p);
        }

        setTimeout(function () {
            container.remove();
        }, duration + 1200);
    }

    window.fireConfetti = fireConfetti;

    // Auto-fire if the success message about lesson completion is present
    document.addEventListener('DOMContentLoaded', function () {
        const successEls = document.querySelectorAll('.alert-success, .alert, [data-confetti]');
        successEls.forEach(function (el) {
            const text = (el.textContent || '').toLowerCase();
            if (text.indexOf('terminée') !== -1 || text.indexOf('terminé') !== -1 || el.hasAttribute('data-confetti')) {
                fireConfetti();
            }
        });
    });
})();
