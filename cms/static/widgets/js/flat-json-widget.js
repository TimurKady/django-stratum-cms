(function ($) {
  if (!$) {
    return;
  }

  class FlatJsonWidget {
    constructor($widget) {
      this.$widget = $widget;
      this.$tableBody = $widget.find("tbody");
      this.$addRowBtn = $widget.find(".add-row");
      this.$toggleBtn = $widget.find(".toggle-json");
      this.$textarea = $widget.find("textarea");
      this.$aceDiv = $widget.find(".flat-json-ace");
      this.aceId = this.$aceDiv.attr("id");
      this.editor = null;
      this.aceEnabled = false;
      this.$typeSelect = this.findTypeSelect();
    }

    init() {
      if (this.$widget.data("flatJsonInitialized")) {
        return;
      }
      this.$widget.data("flatJsonInitialized", true);
      this.bindEvents();
      this.renderInitialData();
      this.toggleAriaExpanded(false);
      if (this.invalidInitial) this.toggleEditor();

      if (this.$typeSelect.length && this.$typeSelect.val()) {
        this.handleTypeChange();
      }
    }

    bindEvents() {
      this.$addRowBtn.on("click", () => {
        this.addRow(this.getTypeKey());
      });

      this.$tableBody.on("click", ".delete-row", (event) => {
        $(event.currentTarget).closest("tr").remove();
      });

      this.$toggleBtn.on("click", (event) => {
        event.preventDefault();
        this.toggleEditor();
      });

      if (this.$typeSelect.length) {
        this.$typeSelect.on("change", () => {
          this.handleTypeChange();
        });
      }

      this.$widget.closest("form").on("submit", () => {
        if (this.aceEnabled && this.editor) {
          this.$textarea.val(this.editor.getValue());
        } else {
          const data = this.collectData();
          this.$textarea.val(JSON.stringify(data));
        }
      });
    }

    findTypeSelect() {
      const $localScope = this.$widget.closest(".inline-related, .form-row");
      const $scope = $localScope.length ? $localScope : this.$widget.closest("form");
      const $searchScope = $scope.length ? $scope : this.$widget;
      const $roleSelect = $searchScope.find('select[data-flat-json-role="type"]').first();

      if ($roleSelect.length) {
        return $roleSelect;
      }

      const $namedSelect = $searchScope
        .find('select[name*="type"]')
        .filter(function () {
          const name = $(this).attr("name") || "";
          return /(^|[-_])type$/.test(name);
        })
        .first();

      return $namedSelect;
    }

    getModelFromName(name) {
      if ((name || "").includes("metadata")) {
        return "SchemaMetaOption";
      }
      if ((name || "").includes("schema_validators")) {
        return "SchemaValidator";
      }
      return null;
    }

    getTypeKey() {
      if (!this.$typeSelect.length) {
        return null;
      }
      const model = this.getModelFromName(this.$typeSelect.attr("name"));
      const type = this.$typeSelect.val();
      if (!model || !type) {
        return null;
      }
      return `${model}:${type}`;
    }

    handleTypeChange() {
      const typeKey = this.getTypeKey();
      if (!typeKey) {
        this.updateKeyInputs("");
        return;
      }

      const cachedOptions = FlatJsonWidget.keyOptionsCache[typeKey];
      if (cachedOptions) {
        this.updateKeyInputs(cachedOptions);
        return;
      }

      const [model, type] = typeKey.split(":");
      $.get("/api/flat/", { model: model, type: type }, (data) => {
        FlatJsonWidget.keyOptionsCache[typeKey] = data.results || "";
        this.updateKeyInputs(FlatJsonWidget.keyOptionsCache[typeKey]);
      });
    }

    collectData() {
      const data = {};
      this.$tableBody.find("tr").each(function () {
        const key = $(this).find(".key, .key-select").val();
        const $input = $(this).find(".value");
        let value = $input.val();
        if ($input.data("originalText") === value) value = $input.data("originalValue");
        if (key) {
          data[key] = value;
        }
      });
      return data;
    }

    addRow(typeKey = null, key = "", value = "") {
      const $row = $("<tr>");
      const $keyCell = $("<td>").addClass("key-cell");
      let $keyInput;

      if (
        typeKey &&
        FlatJsonWidget.keyOptionsCache[typeKey] &&
        FlatJsonWidget.keyOptionsCache[typeKey].length
      ) {
        $keyInput = $("<select>")
          .addClass("key-select")
          .html(FlatJsonWidget.keyOptionsCache[typeKey]);
        if (key) {
          $keyInput.val(key);
        }
      } else {
        $keyInput = $("<input>").attr("type", "text").addClass("key").val(key);
      }

      $keyCell.append($keyInput);

      const displayValue = typeof value === "string" ? value : JSON.stringify(value);
      const $valueCell = $("<td>").append(
        $("<input>").attr("type", "text").addClass("value").val(displayValue).data("originalText", displayValue).data("originalValue", value)
      );

      const $deleteCell = $("<td>").append(
        $("<button>").attr("type", "button").addClass("delete-row").text("✕")
      );

      $row.append($keyCell, $valueCell, $deleteCell);
      this.$tableBody.append($row);
    }

    renderTable(data, typeKey = null) {
      this.$tableBody.empty();
      Object.keys(data).forEach((key) => {
        this.addRow(typeKey, key, data[key]);
      });
    }

    updateKeyInputs(optionsHtml) {
      const hasOptions = Boolean(optionsHtml && optionsHtml.length);

      this.$tableBody.find("tr").each(function () {
        const $row = $(this);
        const $keyCell = $row.find(".key-cell");
        const $keySelect = $row.find("select.key-select");
        const $keyInput = $row.find("input.key");
        const currentValue = $keySelect.length ? $keySelect.val() : $keyInput.val();

        if (hasOptions) {
          if ($keySelect.length) {
            $keySelect.html(optionsHtml).val(currentValue);
          } else {
            const $newSelect = $("<select>")
              .addClass("key-select")
              .html(optionsHtml)
              .val(currentValue || "");
            $keyCell.find("input.key").replaceWith($newSelect);
          }
        } else if ($keySelect.length) {
          const $newInput = $("<input>")
            .attr("type", "text")
            .addClass("key")
            .val(currentValue || "");
          $keySelect.replaceWith($newInput);
        }
      });
    }

    toggleEditor() {
      this.aceEnabled = !this.aceEnabled;
      this.toggleAriaExpanded(this.aceEnabled);

      if (this.aceEnabled) {
        const data = this.collectData();
        const initialRaw = this.invalidInitial ? this.$textarea.val() : null;
        this.invalidInitial = false;
        this.$tableBody.closest("table").hide();
        this.$addRowBtn.hide();
        this.$aceDiv.show();

        if (!this.editor) {
          this.editor = ace.edit(this.aceId);
          this.editor.setTheme("ace/theme/github");
          this.editor.session.setMode("ace/mode/json");
          this.editor.session.setUseWorker(false);
          this.editor.setValue(initialRaw === null ? JSON.stringify(data, null, 2) : initialRaw, -1);
          const status = $("<p>").attr("role", "status");
          const format = $("<button type='button'>").text("Format JSON");
          this.$aceDiv.after(status, format);
          this.$jsonStatus = status;
          this.$jsonFormat = format;
          const validate = () => {
            try { JSON.parse(this.editor.getValue()); status.text("Valid JSON"); return true; }
            catch (error) { status.text("Invalid JSON: " + error.message); return false; }
          };
          format.on("click", () => { if (validate()) this.editor.setValue(JSON.stringify(JSON.parse(this.editor.getValue()), null, 2), -1); });
          this.editor.session.on("change", validate);
          validate();
          this.editor.session.on("change", () => {
            this.$textarea.val(this.editor.getValue());
          });
          this.editor.resize();
        } else {
          this.editor.setValue(JSON.stringify(data, null, 2));
          this.editor.resize();
        }

        this.$jsonStatus.show();
        this.$jsonFormat.show();

        this.$toggleBtn.text("Table Editor");
      } else {
        try {
          const data = JSON.parse(this.editor.getValue());
          this.renderTable(data, this.getTypeKey());
        } catch (error) {
          alert("Invalid JSON");
          this.aceEnabled = true;
          this.toggleAriaExpanded(true);
          return;
        }

        this.$tableBody.closest("table").show();
        this.$addRowBtn.show();
        this.$aceDiv.hide();
        this.$jsonStatus.hide();
        this.$jsonFormat.hide();
        this.$toggleBtn.text("JSON Editor");
      }
    }

    toggleAriaExpanded(expanded) {
      this.$toggleBtn.attr("aria-expanded", expanded ? "true" : "false");
    }

    renderInitialData() {
      try {
        const initialData = JSON.parse(this.$textarea.val());
        this.renderTable(initialData, this.getTypeKey());
      } catch (error) {
        this.invalidInitial = true;
        this.renderTable({});
      }
    }
  }

  FlatJsonWidget.keyOptionsCache = {};

  function initFlatJsonWidget(context) {
    $(context)
      .find(".flat-json-widget")
      .each(function () {
        const $widget = $(this);
        const widgetInstance = new FlatJsonWidget($widget);
        widgetInstance.init();
      });
  }

  $(function () {
    initFlatJsonWidget(document);
    $(document).on("formset:added", function (event) {
      initFlatJsonWidget(event.target);
    });
  });
})(typeof django !== "undefined" && django.jQuery
  ? django.jQuery
  : (typeof jQuery !== "undefined" ? jQuery : null));
