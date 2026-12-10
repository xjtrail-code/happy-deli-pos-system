        const password = document.getElementById("password");
        const toggle = document.getElementById("togglePassword");

        toggle.addEventListener("click", function () {
            const isHidden = password.type === "password";

            password.type = isHidden ? "text" : "password";

            this.innerHTML = isHidden
                ? '<i class="bi bi-eye-slash-fill"></i>'
                : '<i class="bi bi-eye-fill"></i>';

            this.setAttribute(
                "aria-label",
                isHidden ? "Hide password" : "Show password"
            );

            this.setAttribute("aria-pressed", String(isHidden));
        });
    
