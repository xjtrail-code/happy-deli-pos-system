    const categoryModal = document.getElementById('categoryModal');
    const categoryForm = document.getElementById('categoryForm');
    const categoryAction = document.getElementById('categoryAction');
    const categoryId = document.getElementById('categoryId');
    const categoryName = document.getElementById('categoryName');
    const categoryDescription = document.getElementById('categoryDescription');
    const categoryModalTitle = document.getElementById('categoryModalTitle');
    const saveCategoryButton = document.getElementById('saveCategoryButton');
    const categorySearch = document.getElementById('categorySearch');
    const categoryRows = Array.from(document.querySelectorAll('.category-row'));
    const noCategoryResults = document.getElementById('noCategoryResults');

    document.getElementById('addCategoryButton').addEventListener('click', function () {
        categoryForm.reset();
        categoryAction.value = 'add';
        categoryId.value = '';
        categoryModalTitle.textContent = 'Add Category';
        saveCategoryButton.innerHTML =
            '<i class="bi bi-check-lg me-1" aria-hidden="true"></i>Save Category';
    });

    document.querySelectorAll('.edit-category-btn').forEach(function (button) {
        button.addEventListener('click', function () {
            categoryAction.value = 'edit';
            categoryId.value = button.dataset.id;
            categoryName.value = button.dataset.name;
            categoryDescription.value = button.dataset.description;
            categoryModalTitle.textContent = 'Edit Category';
            saveCategoryButton.innerHTML =
                '<i class="bi bi-check-lg me-1" aria-hidden="true"></i>Save Changes';
        });
    });

    categorySearch.addEventListener('input', function () {
        const searchTerm = categorySearch.value.trim().toLowerCase();
        let visibleCount = 0;

        categoryRows.forEach(function (row) {
            const matches = row.dataset.search.includes(searchTerm);
            row.hidden = !matches;

            if (matches) {
                visibleCount += 1;
            }
        });

        noCategoryResults.hidden = visibleCount > 0 || categoryRows.length === 0;
    });
