import type { PlanNextTerm } from '../unavailable';

// Mock-mode sample, consistent with the mock record in api/mock/data.ts (4 passed, 5 in progress).
export const planSample: Record<'en' | 'ar', PlanNextTerm> = {
  "en": {
    "term": "Spring 2027",
    "registrationOpens": "18 January",
    "open": [
      {
        "code": "CSE241",
        "name": "Data Structures",
        "credits": 3,
        "why": "Open if you pass Structured Programming (CSE121) this term.",
        "conditional": true
      },
      {
        "code": "CSE231",
        "name": "Computer Organization",
        "credits": 3,
        "why": "Open if you pass Digital Logic Design (CSE142) this term.",
        "conditional": true
      },
      {
        "code": "PHM113",
        "name": "Differential Equations",
        "credits": 3,
        "why": "Open if you pass Calculus II (PHM112) this term.",
        "conditional": true
      },
      {
        "code": "ECE111",
        "name": "Electric Circuits",
        "credits": 3,
        "why": "Calculus I (PHM111) passed, B.",
        "conditional": false
      },
      {
        "code": "HUM211",
        "name": "Engineering Economics",
        "credits": 3,
        "why": "No prerequisite.",
        "conditional": false
      },
      {
        "code": "PHY101",
        "name": "Physics 1",
        "credits": 3,
        "why": "No prerequisite.",
        "conditional": false
      }
    ],
    "blocked": [
      {
        "code": "CSE242",
        "name": "Algorithms",
        "credits": 3,
        "missing": "Data Structures (CSE241). Earliest: Fall 2027."
      },
      {
        "code": "CSE261",
        "name": "Databases",
        "credits": 3,
        "missing": "Data Structures (CSE241). Earliest: Fall 2027."
      },
      {
        "code": "CSE341",
        "name": "Operating Systems",
        "credits": 3,
        "missing": "Algorithms (CSE242). Earliest: Spring 2028."
      }
    ],
    "passed": [
      {
        "code": "CSE141",
        "name": "Computing Fundamentals",
        "credits": 3,
        "grade": "A-"
      },
      {
        "code": "PHM111",
        "name": "Calculus I",
        "credits": 3,
        "grade": "B"
      },
      {
        "code": "HUM121",
        "name": "Technical Writing",
        "credits": 3,
        "grade": "B+"
      },
      {
        "code": "MEC111",
        "name": "Engineering Drawing",
        "credits": 3,
        "grade": "C+"
      }
    ]
  },
  "ar": {
    "term": "ربيع 2027",
    "registrationOpens": "18 يناير",
    "open": [
      {
        "code": "CSE241",
        "name": "هياكل البيانات",
        "credits": 3,
        "why": "متاحة لو نجحت في البرمجة الهيكلية (CSE121) الترم ده.",
        "conditional": true
      },
      {
        "code": "CSE231",
        "name": "تنظيم الحاسب",
        "credits": 3,
        "why": "متاحة لو نجحت في تصميم المنطق الرقمي (CSE142) الترم ده.",
        "conditional": true
      },
      {
        "code": "PHM113",
        "name": "المعادلات التفاضلية",
        "credits": 3,
        "why": "متاحة لو نجحت في التفاضل والتكامل 2 (PHM112) الترم ده.",
        "conditional": true
      },
      {
        "code": "ECE111",
        "name": "الدوائر الكهربية",
        "credits": 3,
        "why": "نجحت في التفاضل والتكامل 1 (PHM111)، B.",
        "conditional": false
      },
      {
        "code": "HUM211",
        "name": "الاقتصاد الهندسي",
        "credits": 3,
        "why": "ملهاش متطلب سابق.",
        "conditional": false
      },
      {
        "code": "PHY101",
        "name": "فيزياء 1",
        "credits": 3,
        "why": "ملهاش متطلب سابق.",
        "conditional": false
      }
    ],
    "blocked": [
      {
        "code": "CSE242",
        "name": "الخوارزميات",
        "credits": 3,
        "missing": "هياكل البيانات (CSE241). أقرب ترم: خريف 2027."
      },
      {
        "code": "CSE261",
        "name": "قواعد البيانات",
        "credits": 3,
        "missing": "هياكل البيانات (CSE241). أقرب ترم: خريف 2027."
      },
      {
        "code": "CSE341",
        "name": "نظم التشغيل",
        "credits": 3,
        "missing": "الخوارزميات (CSE242). أقرب ترم: ربيع 2028."
      }
    ],
    "passed": [
      {
        "code": "CSE141",
        "name": "أساسيات الحوسبة",
        "credits": 3,
        "grade": "A-"
      },
      {
        "code": "PHM111",
        "name": "التفاضل والتكامل 1",
        "credits": 3,
        "grade": "B"
      },
      {
        "code": "HUM121",
        "name": "الكتابة الفنية",
        "credits": 3,
        "grade": "B+"
      },
      {
        "code": "MEC111",
        "name": "الرسم الهندسي",
        "credits": 3,
        "grade": "C+"
      }
    ]
  }
};
