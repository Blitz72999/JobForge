// Runs inside the selected tab. Read the posting or inspect form controls on request, then
// apply only the fields the user reviewed.
(() => {
  if (globalThis.jobforgeLoaded) return;
  globalThis.jobforgeLoaded = true;
  const adapters = [
    [
      /greenhouse/i,
      "Greenhouse",
      "#header .app-title, .job__title h1",
      ".company-name",
      "#content, .job__description",
    ],
    [
      /lever\.co/i,
      "Lever",
      ".posting-headline h2",
      ".main-header-text",
      ".section-wrapper",
    ],
    [
      /workday|myworkdayjobs/i,
      "Workday",
      '[data-automation-id="jobPostingHeader"]',
      '[data-automation-id="companyName"]',
      '[data-automation-id="jobPostingDescription"]',
    ],
    [/ashbyhq/i, "Ashby", "h1", "header a", "main"],
    [
      /smartrecruiters/i,
      "SmartRecruiters",
      ".job-title",
      ".company-name",
      ".job-sections",
    ],
    [
      /icims/i,
      "iCIMS",
      ".iCIMS_Header h1",
      ".iCIMS_Company",
      ".iCIMS_JobContent",
    ],
    [
      /linkedin/i,
      "LinkedIn",
      "h1",
      ".job-details-jobs-unified-top-card__company-name",
      ".jobs-description",
    ],
    [
      /indeed/i,
      "Indeed",
      ".jobsearch-JobInfoHeader-title",
      '[data-testid="inlineHeader-companyName"]',
      "#jobDescriptionText",
    ],
    [
      /usajobs/i,
      "USAJOBS",
      "h1",
      ".usajobs-joa-banner__dept",
      "main, #overview",
    ],
  ];
  const [, source, title, company, description] = adapters.find((x) =>
    x[0].test(location.hostname),
  ) || [
    null,
    "Company",
    "h1",
    '[itemprop="hiringOrganization"]',
    '[itemprop="description"],main',
  ];
  const read = (q) => document.querySelector(q)?.innerText?.trim() || "";
  // A Workday posting or a job board can be embedded on a company domain.
  // Use specific visible posting nodes before falling back to a generic main.
  const embeddedDescription =
    '[data-automation-id="jobPostingDescription"],#jobDescriptionText,.job__description,.jobs-description,.iCIMS_JobContent,.job-sections,[data-testid="job-description"]';
  const tidy = (s) =>
    s
      .replace(/[_*:-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  // Parse provider markup in an inert template. Never copy application
  // fields, scripts or navigation into the job description.
  function postingText(value) {
    if (typeof value !== "string") return "";
    const template = document.createElement("template");
    template.innerHTML = value.replace(
      /<\/(?:li|p|div|h[1-6])>|<br\s*\/?>/gi,
      "$&\n",
    );
    template.content
      .querySelectorAll(
        "script,style,noscript,form,input,textarea,select,button,nav,aside,footer,[contenteditable],[role=textbox],[role=form],.related-jobs,.recommended-jobs,[hidden],[aria-hidden=true]",
      )
      .forEach((x) => x.remove());
    return template.content.textContent
      .split("\n")
      .map((x) => x.trim())
      .filter(Boolean)
      .join("\n");
  }
  // A structured description may contain only the introduction. Collect
  // adjacent, visibly labeled sections on the same posting, stopping at
  // the next heading, form or unrelated panel.
  function postingSections(scope) {
    const sections = [];
    const headings = "h2,h3,h4,h5,h6,[role=heading],strong,b";
    const labels =
      /^(?:(?:job|key|essential|primary|main|minimum|required|basic|desired|preferred|technical|additional|core|education|position) )?(?:description|responsibilities|duties|duties and responsibilities|skills|skills and abilities|qualifications|requirements|education|experience|benefits|how to apply|required documents|how you will be evaluated|what you.ll do|what you.ll need)$/i;
    const root =
      scope ||
      document.querySelector("main,article,[role=main]") ||
      document.body;
    for (const h of root.querySelectorAll(headings)) {
      if (
        !h.getClientRects().length ||
        h.closest(
          "nav,aside,form,footer,[hidden],[aria-hidden=true],[contenteditable],[role=textbox],[role=form]",
        )
      )
        continue;
      const label = h.innerText.trim().replace(/[ :：]+$/, "");
      if (!labels.test(label)) continue;
      let start = h;
      // A styled label is often the only child in a paragraph or wrapper.
      while (
        start.parentElement !== root &&
        start.parentElement &&
        !start.nextElementSibling &&
        tidy(start.parentElement.innerText) === tidy(label)
      )
        start = start.parentElement;
      const parts = [];
      for (let n = start.nextElementSibling; n; n = n.nextElementSibling) {
        if (
          n.matches(
            "form,aside,footer,nav,button,input,textarea,select,h1,[contenteditable],[role=textbox],[role=form],[aria-hidden=true]," +
              headings,
          ) ||
          n.querySelector("form,h1,h2,h3,h4,h5,h6,[role=heading]")
        )
          break;
        if (
          n.querySelector("strong,b") &&
          labels.test(tidy(n.querySelector("strong,b").innerText))
        )
          break;
        if (n.getClientRects().length) parts.push(postingText(n.innerHTML));
        if (parts.length >= 80) break;
      }
      if (parts.length) sections.push([label, parts]);
    }
    return sections;
  }

  function combinedPosting(job, details, scope) {
    let body = details;
    let known = tidy(body);
    const groups = [
      ["Responsibilities", job.responsibilities],
      ["Qualifications", job.qualifications],
      ["Skills", job.skills],
      ["Experience", job.experienceRequirements],
      ["Education", job.educationRequirements],
      ["Benefits", job.jobBenefits],
    ].map(([label, value]) => [label, [value].flat().map(postingText)]);
    for (const [label, parts] of [...groups, ...postingSections(scope)]) {
      const extra = [];
      for (const part of parts) {
        for (const line of part.split("\n")) {
          const key = tidy(line);
          if (!key || known.includes(key)) continue;
          extra.push(line);
          known += " " + key;
        }
      }
      if (extra.length) body += "\n\n" + label + "\n" + extra.join("\n");
    }
    return body.trim();
  }
  const platformFields = {
    Workday: [
      '[data-automation-id^="formField"]',
      '[data-automation-id="formFieldLabel"]',
    ],
    Greenhouse: [
      ".field,.application-question,.select__container",
      ".field-label,.label",
    ],
    Lever: [
      ".application-question,.application-field",
      ".application-label,.application-question-label",
    ],
    Ashby: [
      '.ashby-application-form-field-entry,[data-testid="application-form-field"]',
      ".ashby-application-form-question-title",
    ],
    iCIMS: [
      ".iCIMS_Field,.iCIMS_TableRow,.iCIMS_FormField",
      ".iCIMS_Label,.iCIMS_FormFieldLabel",
    ],
  };
  const [wrapper, caption] = platformFields[source] || [".field", "label"];
  const visible = (x) =>
    x?.isConnected &&
    x.getClientRects().length &&
    getComputedStyle(x).visibility !== "hidden" &&
    !x.closest("[hidden],[inert],[aria-hidden=true]");
  const sensitivePattern =
    /consent|agree|signature|certify|acknowledg|attest|truth|terms|privacy|legally|disabil|medical|health|\brace\b|racial|ethnic|hispanic|gender|sexual|orientation|veteran|military|clearance|citizen|criminal|convict|religio|nationality|national origin|birth|ssn|social security|passport|demograph|\bage\b|captcha|eeo|equal opportunity|self identif|sponsor|\bvisa\b|authori[sz]|eligible|background check|password|verification|identity|right to work|work permit|accommodation|marital|immigration|political|drug test|felony|\bsex\b|relocat|one time code|disclos|\bpin\b/;
  // Combine the clues associated with a control so mapping can recognize a field even when its
  // internal name is vague.
  function describe(x, id, sections) {
    const group =
      x.closest(wrapper) ||
      x.closest(
        '[data-automation-id^="formField-"],.application-question,.iCIMS_Field',
      ) ||
      x.closest(
        "fieldset,[role=group],[role=radiogroup],.application-question,.field,.jobs-easy-apply-form-section__grouping",
      );
    const labelNode = x.labels?.[0]?.cloneNode(true);
    labelNode
      ?.querySelectorAll("input,textarea,select")
      .forEach((n) => n.remove());
    const captionText = (
      group?.querySelector('[data-automation-id="formFieldLabel"]') ||
      group?.querySelector(caption)
    )?.innerText?.trim();
    const root = x.getRootNode();
    const aria = (x.getAttribute("aria-labelledby") || "")
      .split(/\s+/)
      .map((id) => root.getElementById(id)?.textContent)
      .join(" ")
      .trim();
    const label = (
      x.getAttribute("aria-label") ||
      aria ||
      labelNode?.textContent?.trim() ||
      captionText ||
      x.placeholder ||
      x.name ||
      x.getAttribute("data-automation-id") ||
      x.id ||
      ""
    ).trim();
    const choice = ["radio", "checkbox"].includes(x.type);
    const question =
      (choice
        ? group?.querySelector("legend,[role=heading]")?.innerText ||
          captionText
        : null) || label;
    const auto = x.getAttribute("data-automation-id") || "";
    const groupId = group?.getAttribute("data-automation-id") || "";
    const full = tidy(
      [question, label, x.name, x.autocomplete, groupId, auto, x.id]
        .join(" ")
        .replace(/([a-z])([A-Z])/g, "$1 $2"),
    );
    const sensitive = sensitivePattern.test(
      full +
        " " +
        tidy(group?.querySelector("legend")?.innerText || "") +
        " " +
        tidy(captionText || "") +
        " " +
        tidy(
          x
            .closest("fieldset,[role=radiogroup]")
            ?.querySelector("legend,[role=heading]")?.innerText || "",
        ),
    );
    const section = x.closest(
      '[data-automation-id^=workExperienceSection],[data-automation-id^=educationSection],[data-automation-id^="workExperience-"],[data-automation-id^="education-"],.work-experience,.education-entry,[data-section],fieldset',
    );
    const context = tidy(
      [
        section?.getAttribute("data-automation-id"),
        section?.dataset.section,
        section?.className,
        section?.querySelector("legend,h2,h3,[role=heading]")?.innerText,
      ].join(" "),
    );
    const asksForText =
      /\?|^(describe|explain|tell |give |why |how |what |please )/i.test(
        question,
      );
    const history = asksForText
      ? ""
      : /education|school|university|college|degree|major/.test(context || full)
        ? "schools"
        : /work ?experience|employment|previous employer|work history|previous company|job title|role description/.test(
              context || full,
            )
          ? "roles"
          : "";
    let row = 0;
    if (history) {
      const index = (x.name || x.id || "").match(/\[(\d+)\]/);
      if (section) {
        if (!sections[history].includes(section))
          sections[history].push(section);
        row = sections[history].indexOf(section);
      } else if (index) row = +index[1];
    }
    const combo =
      x.getAttribute("role") === "combobox" ||
      x.getAttribute("aria-haspopup") === "listbox";
    const value =
      x.type === "file" ? (x.files.length ? "attached" : "") : x.value || "";
    const required =
      x.required ||
      x.getAttribute("aria-required") === "true" ||
      /\*/.test(question) ||
      group?.getAttribute("aria-required") === "true" ||
      !!group?.querySelector(".required,.iCIMS_Required");
    const filled = choice
      ? x.checked ||
        (x.type === "radio" &&
          x.name &&
          Array.from(x.ownerDocument.getElementsByName(x.name)).some(
            (n) => n.checked && n.form === x.form,
          ))
      : value.trim().length > 0;
    const help = (x.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .map((id) => root.getElementById(id)?.innerText)
      .join(" ");
    function cap(unit, explicit) {
      const nums = [
        ...(question + " " + help).matchAll(
          new RegExp("([0-9][0-9,]*)[ -]*" + unit + "s?\\b", "gi"),
        ),
      ].map((m) => Number(m[1].replaceAll(",", "")));
      const limits = [explicit, ...nums].filter((n) => n > 0);
      return limits.length ? Math.min(...limits) : 0;
    }
    return {
      id,
      label,
      question,
      full,
      sensitive,
      history,
      row,
      combo,
      required: !!required,
      missing: !!required && !filled,
      type: x.type || "custom",
      value: sensitive ? "" : value,
      checked: choice && filled,
      characters: cap("character", x.maxLength),
      words: cap("word"),
      options: x.options
        ? Array.from(x.options)
            .filter((o) => !o.disabled)
            .map((o) => o.text)
        : [],
    };
  }
  let fields = [],
    snapshot = [],
    scanId;
  // Scan only accessible, visible documents. Third-party frames need
  // their own tab and user grant. Never request broad iframe permissions.
  function controls(root, nodes) {
    for (const x of root.querySelectorAll("*")) {
      if (
        x.matches(
          "input,textarea,select,[role=combobox],button[type=button][aria-haspopup=listbox]",
        )
      )
        nodes.push(x);
      if (x.shadowRoot && visible(x)) controls(x.shadowRoot, nodes);
      if (x.localName === "iframe" && visible(x)) {
        try {
          const doc = x.contentDocument;
          // srcdoc inherits its parent's origin even though its URL has none.
          if (doc?.defaultView?.origin === location.origin)
            controls(doc, nodes);
        } catch {
          /* An inaccessible frame stays manual. */
        }
      }
    }
    return nodes;
  }
  function inspect() {
    const nodes = controls(document, []).filter(
      (x) =>
        visible(x) &&
        !x.disabled &&
        x.getAttribute("aria-disabled") !== "true" &&
        (!x.readOnly || x.getAttribute("role") === "combobox") &&
        (!x.matches("button") || x.type === "button") &&
        ![
          "submit",
          "reset",
          "hidden",
          "image",
          "password",
          "range",
          "color",
        ].includes(x.type) &&
        !(
          x.type === "button" &&
          !x.matches("[role=combobox],[aria-haspopup=listbox]")
        ) &&
        !(x.matches("[role=combobox]") && x.querySelector("input")),
    );
    const sections = { roles: [], schools: [] };
    return { nodes, items: nodes.map((x, i) => describe(x, i, sections)) };
  }
  // Collect a fresh inventory for the assistant. Multi-step sites can replace controls between
  // screens.
  function scan() {
    const result = inspect();
    fields = result.nodes;
    snapshot = result.items;
    scanId = crypto.randomUUID?.() || String(Math.random());
    return snapshot;
  }
  const instance = crypto.randomUUID?.() || String(Math.random());
  // Extract posting information from the current page for review before sending it to JobForge.
  function pageInfo() {
    const step =
      read(
        '[aria-current=step],[data-automation-id="progressBarActiveStep"],.iCIMS_StepActive',
      ) ||
      read("h2,h1") ||
      "Application";
    const count = document.querySelectorAll(
      'form input:not([type=hidden]),form textarea,form select,[role=combobox],[data-automation-id^="formField"]',
    ).length;
    return {
      instance,
      origin: location.origin,
      source,
      step: step.slice(0, 90),
      count,
      application:
        !!count &&
        (source !== "Company" ||
          !!document.querySelector(
            'input[type=file],textarea,form[action*="apply"]',
          ) ||
          /apply|application/i.test(step)),
    };
  }
  async function choose(x, text) {
    x.focus();
    if (x.matches("button[type=button]")) x.click();
    else
      x.dispatchEvent(
        new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }),
      );
    const search = x.matches("input[role=combobox]") && !x.readOnly;
    for (let i = 0; i < 15; i++) {
      if (i === 2 && search && visible(x) && !x.value) {
        Object.getOwnPropertyDescriptor(
          HTMLInputElement.prototype,
          "value",
        ).set.call(x, text);
        x.dispatchEvent(new Event("input", { bubbles: true }));
      }
      await new Promise((resolve) => setTimeout(resolve, 80));
      const list =
        x
          .getRootNode()
          .getElementById(
            x.getAttribute("aria-controls") || x.getAttribute("aria-owns"),
          ) ||
        x
          .closest(
            ".field,[data-automation-id^=formField],.application-question",
          )
          ?.querySelector("[role=listbox]");
      if (!visible(x)) return false;
      if (!list) continue;
      const options = Array.from(list.querySelectorAll("[role=option]")).filter(
        (o) =>
          visible(o) &&
          !o.closest(
            "a,button:not([type=button]),[disabled],[aria-disabled=true]",
          ) &&
          tidy(o.innerText) === tidy(text),
      );
      if (options.length === 1) {
        options[0].click();
        return true;
      }
    }
    if (search && x.isConnected && x.value === text) {
      Object.getOwnPropertyDescriptor(
        HTMLInputElement.prototype,
        "value",
      ).set.call(x, "");
      x.dispatchEvent(new Event("input", { bubbles: true }));
    }
    return false;
  }
  // Write approved values back into the live controls and let the page observe the changes.
  // Submission remains manual.
  async function apply(entries, expected) {
    let filled = 0;
    for (const { id, text } of entries) {
      if (expected && expected !== scanId) break;
      const x = fields[id],
        prior = snapshot[id];
      if (!visible(x) || !text || prior.sensitive || prior.type === "file")
        continue;
      const current = inspect(),
        f = current.items[current.nodes.indexOf(x)];
      if (
        !f ||
        f.sensitive ||
        [
          "label",
          "full",
          "question",
          "type",
          "value",
          "checked",
          "history",
          "row",
        ].some((k) => prior[k] !== f[k]) ||
        f.checked ||
        (f.characters && text.length > f.characters) ||
        (f.words && text.trim().split(/\s+/).length > f.words)
      )
        continue;
      if (f.type === "radio" || f.type === "checkbox") {
        if (
          f.type === "radio" &&
          ![f.label, f.value].some((v) => tidy(v) === tidy(text))
        )
          continue;
        x.click();
        filled += Number(x.checked);
        continue;
      }
      if (f.value && !x.options) continue;
      if (x.options) {
        const option = Array.from(x.options).find(
          (o) => !o.disabled && tidy(o.text) === tidy(text),
        );
        if (!option) continue;
        x.value = option.value;
      } else if (f.combo) {
        filled += Number(await choose(x, text));
        continue;
      } else {
        Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(x),
          "value",
        )?.set?.call(x, text);
        if (x.value !== text) {
          x.value = "";
          continue;
        }
      }
      for (const type of ["input", "change"])
        x.dispatchEvent(new Event(type, { bubbles: true }));
      filled++;
    }
    return { filled, skipped: entries.length - filled };
  }
  browser.runtime.onMessage.addListener((msg) => {
    if (msg.type === "scan") return Promise.resolve(scan());
    if (msg.type === "page") return Promise.resolve(pageInfo());
    if (msg.type === "review")
      return Promise.resolve({ ...pageInfo(), fields: scan(), scanId });
    if (msg.type === "apply") return apply(msg.entries, msg.scanId);
    if (msg.type === "posting" || msg.type === "savedDescription") {
      const automatic = msg.type === "savedDescription";
      if (
        automatic &&
        (window.top !== window ||
          msg.path !== location.origin + location.pathname)
      )
        return Promise.resolve(null);
      let postings = 0;
      let job = {};
      for (const script of document.querySelectorAll(
        'script[type="application/ld+json"]',
      )) {
        try {
          const data = JSON.parse(script.textContent);
          const entries = [data]
            .flat()
            .flatMap((x) => [
              x,
              ...(Array.isArray(x?.["@graph"]) ? x["@graph"] : []),
            ])
            .filter((x) => [x?.["@type"]].flat().includes("JobPosting"));
          postings += entries.length;
          job = entries[0] || job;
        } catch {}
      }
      if (automatic) {
        // Avoid generic main/body fallbacks, selected text, and application
        // controls. A list of multiple job cards cannot identify the owner.
        if (
          postings > 1 ||
          document.querySelector(
            "[role=dialog] form,form input[type=file]:focus",
          )
        )
          return Promise.resolve(null);
        const canonicalPath = (value) => {
          const u = new URL(value, location.href);
          const host = u.hostname.replace(/^www\./, "");
          const name = u.pathname.replace(/\/+$/, "");
          if (host === "linkedin.com")
            return (
              host + name.replace(/^(\/jobs\/view\/)(?:[^/]*-)?(\d+)$/, "$1$2")
            );
          return host + name;
        };
        if (job.url) {
          try {
            if (canonicalPath(job.url) !== canonicalPath(location.href))
              return Promise.resolve(null);
          } catch {
            return Promise.resolve(null);
          }
        }
        const selectors = [
          ".jobs-description__content,.show-more-less-html__markup,.jobs-description",
          '[data-testid="job-description"],[data-automation-id="jobPostingDescription"],[data-test="job-description"],#jobDescriptionText',
          '[itemprop="description"],.job-description,.job__description,#job-description,.job-details__description,.jobDescription,.job-sections,.iCIMS_JobContent',
          ".posting-page .section-wrapper,.posting-page .content",
        ];
        let root;
        for (const selector of selectors) {
          const nodes = [...document.querySelectorAll(selector)].filter(
            (n) =>
              n.getClientRects().length &&
              !n.closest(
                "form,aside,nav,footer,[contenteditable],[hidden],[aria-hidden=true]",
              ),
          );
          const top = nodes.filter(
            (node) =>
              !nodes.some((parent) => parent !== node && parent.contains(node)),
          );
          if (top.length > 1) return Promise.resolve(null);
          if (top.length === 1) {
            root = top[0];
            break;
          }
        }
        // The Professional Group layout puts the required skills in
        // siblings of Description. Capture only recognized labeled blocks.
        const headings = [...document.querySelectorAll("h2,h3,h4")].filter(
          (h) =>
            /^description\s*:?$/i.test(h.innerText.trim()) &&
            h.getClientRects().length &&
            !h.closest(
              "form,aside,nav,footer,[hidden],[contenteditable],[aria-hidden=true]",
            ),
        );
        if (headings.length > 1) return Promise.resolve(null);
        const heading = headings[0];
        const scope = heading?.parentElement || root?.parentElement;
        if (!root && !heading && !postings) return Promise.resolve(null);
        const structured = postingText(job.description);
        const visible = root ? postingText(root.innerHTML) : "";
        const base = visible.length > structured.length ? visible : structured;
        const body = combinedPosting(
          job,
          base,
          scope || document.createElement("div"),
        );
        if (body.length < 260 || body.length > 48000)
          return Promise.resolve(null);
        const org = job.hiringOrganization;
        return Promise.resolve({
          title: String(job.title || read(title) || read("h1") || "").slice(
            0,
            350,
          ),
          company: String(
            (typeof org === "string" ? org : org?.name) ||
              read(company) ||
              read(".topcard__org-name-link") ||
              "",
          ).slice(0, 250),
          description: body,
        });
      }
      // Only send ordinary string metadata through the strict desktop API.
      // Structured postings sometimes expose names and dates as objects.
      const addr = [job.jobLocation].flat()[0]?.address;
      const qualifications =
        source === "USAJOBS"
          ? read(
              "#qualifications, #qualifications-section, [data-section=qualifications]",
            )
          : "";
      const details = (
        postingText(job.description) ||
        read(embeddedDescription) ||
        postingText(document.querySelector(description)?.innerHTML) ||
        postingText(
          document.querySelector(
            "main, article, [role=main], .job-description, #job-description",
          )?.innerHTML,
        ) ||
        window.getSelection()?.toString() ||
        ""
      ).trim();
      const salary = job.baseSalary;
      const amount = salary?.value;
      const range =
        typeof amount === "object" && amount
          ? [amount.minValue, amount.maxValue].filter(Boolean).join(" - ") ||
            amount.value
          : amount;
      const pay = range
        ? [salary.currency, range, amount.unitText].filter(Boolean).join(" ")
        : "";
      const selected = window.getSelection()?.toString().trim() || "";
      const useSelection = selected.length > 30;
      const body = useSelection ? selected : combinedPosting(job, details);
      return Promise.resolve({
        source,
        url: location.href,
        title:
          (typeof job.title === "string" ? job.title : "") ||
          read(
            '[data-automation-id="jobPostingHeader"],.job-details-jobs-unified-top-card__job-title,.jobsearch-JobInfoHeader-title',
          ) ||
          read(title) ||
          read("h1") ||
          document.querySelector('meta[property="og:title"]')?.content ||
          document.title,
        salary: pay,
        mode: job.jobLocationType === "TELECOMMUTE" ? "Remote" : "",
        company:
          (typeof job.hiringOrganization === "string"
            ? job.hiringOrganization
            : job.hiringOrganization?.name) ||
          read(
            '[data-automation-id="companyName"],[data-testid="inlineHeader-companyName"],.job-details-jobs-unified-top-card__company-name,.company-name',
          ) ||
          read(company) ||
          document.querySelector(
            '[itemprop="hiringOrganization"] [itemprop="name"],meta[property="og:site_name"]',
          )?.content ||
          "",
        description: (!useSelection &&
        qualifications &&
        !body.includes(qualifications)
          ? qualifications + "\n" + body
          : body
        ).slice(0, 45000),
        specialized: useSelection ? "" : qualifications.slice(0, 12000),
        employment: [job.employmentType]
          .flat()
          .filter(Boolean)
          .join(", ")
          .replaceAll("_", " "),
        location:
          [addr?.addressLocality, addr?.addressRegion]
            .filter(Boolean)
            .join(", ") ||
          read(
            '[data-automation-id="locations"],#jobLocationText,.location,.posting-categories .location,.job-details-jobs-unified-top-card__tertiary-description-container',
          ),
        posted: String(job.datePosted || "").slice(0, 10),
        deadline: String(job.validThrough || "").slice(0, 10),
        requisition: job.identifier?.value?.toString() || "",
      });
    }
    return Promise.resolve(source);
  });
})();
