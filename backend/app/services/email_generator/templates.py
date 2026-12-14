"""Phrase banks for template-based application e-mails (FR, EN, AR).

Several variants exist per slot; a deterministic seed per (user, job) picks among them so
two applications are never identical while regeneration stays stable.
"""

PHRASES: dict[str, dict[str, list[str]]] = {
    "fr": {
        "subject": [
            "Candidature — {title} | {name}",
            "Candidature au poste de {title} — {name}",
            "{name} : candidature pour le poste de {title}",
        ],
        "greeting_named": ["Bonjour {contact},"],
        "greeting": ["Madame, Monsieur,", "Bonjour,"],
        "intro_student": [
            "Actuellement en {degree} ({institution}), je me permets de vous adresser ma candidature pour {poste} au sein {de_company}.",
            "En formation en {degree} ({institution}), je souhaite vous proposer ma candidature pour {poste} chez {company}.",
        ],
        "intro_student_short": [
            "Actuellement en formation ({institution}), je vous adresse ma candidature pour {poste} au sein {de_company}.",
        ],
        "intro": [
            "{headline_sentence}Je vous adresse ma candidature pour {poste} au sein {de_company}.",
            "{headline_sentence}C'est avec un grand intérêt que je vous soumets ma candidature pour {poste} chez {company}.",
        ],
        "skills": [
            "Au cours de ma formation et de mes projets, j'ai développé des compétences en {skills}, en lien direct avec les besoins décrits dans votre offre.",
            "Votre offre mentionne {skills} : ce sont précisément des technologies que j'utilise régulièrement dans mes projets.",
            "Je maîtrise notamment {skills}, des compétences au cœur de ce poste.",
        ],
        "project": [
            "J'ai notamment réalisé le projet {project}{subtitle} : {description} ({tech}).",
            "Parmi mes réalisations, le projet {project}{subtitle} illustre bien mon profil : {description}. Technologies utilisées : {tech}.",
        ],
        "project_short": ["J'ai notamment réalisé le projet {project}{subtitle}, avec {tech}."],
        "experience": ["Mon expérience en tant que {role} chez {org} m'a également permis de consolider ces acquis."],
        "company_known": [
            "{company_summary_sentence} Contribuer à vos projets et progresser au sein de vos équipes serait pour moi une belle opportunité.",
            "Ce qui m'attire chez {company}, c'est {company_summary_lower} Rejoindre vos équipes serait pour moi une réelle opportunité.",
        ],
        "company_unknown": [
            "Les missions proposées, centrées sur {focus}, correspondent pleinement à la direction que je souhaite donner à mon parcours.",
            "Ce poste, centré sur {focus}, représente pour moi une excellente occasion de mettre mes compétences au service {de_company}.",
        ],
        "cv": [
            "Vous trouverez ci-joint mon CV, qui détaille mon parcours et mes projets.",
            "Mon CV, joint à ce message, vous permettra d'en savoir plus sur mon parcours.",
        ],
        "cover": ["Ma lettre de motivation est également jointe."],
        "closing": [
            "Je reste à votre disposition pour un entretien et vous remercie de l'attention portée à ma candidature.\n\nJe vous prie d'agréer, Madame, Monsieur, mes salutations distinguées.",
            "Je serais disponible pour échanger avec vous lors d'un entretien. Dans l'attente de votre retour, je vous prie de recevoir mes sincères salutations.",
        ],
        "etype_internship": [" (stage)"],
    },
    "en": {
        "subject": [
            "Application — {title} | {name}",
            "Application for the {title} position — {name}",
            "{name}: application for {title}",
        ],
        "greeting_named": ["Dear {contact},"],
        "greeting": ["Dear Hiring Team,", "Dear {company} Recruitment Team,", "Hello {company} team,"],
        "intro_student": [
            "I am currently in the {degree} programme at {institution}, and I would like to apply for the {title}{etype} position at {company}.",
            "As a student in {degree} at {institution}, I am writing to apply for the {title}{etype} role at {company}.",
        ],
        "intro_student_short": [
            "I am currently a student at {institution}, and I am writing to apply for the {title}{etype} position at {company}.",
        ],
        "intro": [
            "{headline_sentence}I am writing to apply for the {title}{etype} position at {company}.",
            "{headline_sentence}I would like to be considered for the {title}{etype} role at {company}.",
        ],
        "skills": [
            "Through my studies and projects I have built hands-on skills in {skills}, which match the needs described in your posting.",
            "Your posting mentions {skills} — technologies I use regularly in my projects.",
            "My core skills include {skills}, all central to this role.",
        ],
        "project": [
            "For example, in my project {project}{subtitle}, {description} ({tech}).",
            "One project that reflects this is {project}{subtitle}: {description}. Stack: {tech}.",
        ],
        "project_short": [
            "One project that reflects this is {project}{subtitle}, which I built with {tech}.",
            "For example, I built {project}{subtitle} using {tech}.",
        ],
        "experience": ["My experience as {role} at {org} also strengthened these skills."],
        "company_known": [
            "{company_summary_sentence} I would be glad to contribute to this work and grow with your team.",
            "What draws me to {company} is that {company_summary_lower} Joining your team would be a great opportunity.",
        ],
        "company_unknown": [
            "The role's focus on {focus} is exactly the direction I want to take my career.",
            "This position, centred on {focus}, is an excellent opportunity to put my skills to work for {company}.",
        ],
        "cv": [
            "Please find my CV attached for more details on my background and projects.",
            "My CV is attached; it gives a fuller picture of my background.",
        ],
        "cover": ["I have also attached a cover letter."],
        "closing": [
            "I would welcome the opportunity to discuss my application in an interview. Thank you for your time and consideration.\n\nKind regards,",
            "Thank you for considering my application. I look forward to hearing from you.\n\nBest regards,",
        ],
        "etype_internship": [" internship"],
    },
    "ar": {
        "subject": ["طلب ترشح لمنصب {title} — {name}", "ترشح لوظيفة {title} | {name}"],
        "greeting_named": ["السيد(ة) {contact} المحترم(ة)،"],
        "greeting": ["السادة المحترمون،", "تحية طيبة وبعد،"],
        "intro_student": [
            "أنا طالب حاليًا في {degree} بـ{institution}، ويسعدني أن أتقدم بطلب ترشحي لمنصب {title}{etype} لدى {company}.",
        ],
        "intro_student_short": [
            "أنا طالب حاليًا بـ{institution}، ويسعدني أن أتقدم بطلب ترشحي لمنصب {title}{etype} لدى {company}."
        ],
        "intro": ["{headline_sentence}يشرفني أن أتقدم بطلب ترشحي لمنصب {title}{etype} لدى {company}."],
        "skills": [
            "اكتسبت خلال دراستي ومشاريعي مهارات عملية في {skills}، وهي مهارات تتوافق مع متطلبات عرضكم.",
            "يذكر إعلانكم {skills}، وهي تقنيات أستخدمها بانتظام.",
        ],
        "project": ["ومن أبرز مشاريعي مشروع {project}{subtitle}، باستخدام {tech}."],
        "project_short": ["ومن أبرز مشاريعي مشروع {project}، الذي أنجزته باستخدام {tech}."],
        "experience": ["كما مكنتني تجربتي بصفتي {role} لدى {org} من تعزيز هذه المهارات."],
        "company_known": ["{company_summary_sentence} وسأكون سعيدًا بالمساهمة في مشاريعكم."],
        "company_unknown": ["تتوافق مهام هذا المنصب المتعلقة بـ{focus} مع توجهي المهني."],
        "cv": ["تجدون رفقته سيرتي الذاتية التي توضح مساري ومشاريعي."],
        "cover": ["كما أرفقت رسالة تحفيزية."],
        "closing": ["أبقى رهن إشارتكم لإجراء مقابلة، وتفضلوا بقبول فائق التقدير والاحترام."],
        "etype_internship": [" (تدريب)"],
    },
}

CONNECTORS = {"fr": " et ", "en": " and ", "ar": " و"}
