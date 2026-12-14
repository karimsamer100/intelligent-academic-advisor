import type { DegreeRequirements } from '../unavailable';

// Mock-mode sample. Totals agree with the mock summary in api/mock/data.ts (12 earned, 14 this term, 144 required).
export const degreeSample: Record<'en' | 'ar', DegreeRequirements> = {
  "en": {
    "groups": [
      {
        "id": "g0",
        "name": "University requirements",
        "note": "Humanities and languages.",
        "required": 12,
        "earned": 3,
        "inProgress": 2,
        "courses": [
          {
            "code": "HUM121",
            "name": "Technical Writing",
            "status": "passed",
            "grade": "B+"
          },
          {
            "code": "HUM122",
            "name": "Society & Ethics",
            "status": "now",
            "grade": null
          },
          {
            "code": "HUM211",
            "name": "Engineering Economics",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g1",
        "name": "Faculty requirements",
        "note": "Maths, sciences and engineering basics.",
        "required": 36,
        "earned": 6,
        "inProgress": 6,
        "courses": [
          {
            "code": "PHM111",
            "name": "Calculus I",
            "status": "passed",
            "grade": "B"
          },
          {
            "code": "MEC111",
            "name": "Engineering Drawing",
            "status": "passed",
            "grade": "C+"
          },
          {
            "code": "PHM112",
            "name": "Calculus II",
            "status": "now",
            "grade": null
          },
          {
            "code": "PHM121",
            "name": "Linear Algebra",
            "status": "now",
            "grade": null
          },
          {
            "code": "PHM113",
            "name": "Differential Equations",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g2",
        "name": "Discipline core",
        "note": "Computer & AI Engineering courses everyone takes.",
        "required": 72,
        "earned": 3,
        "inProgress": 6,
        "courses": [
          {
            "code": "CSE141",
            "name": "Computing Fundamentals",
            "status": "passed",
            "grade": "A-"
          },
          {
            "code": "CSE121",
            "name": "Structured Programming",
            "status": "now",
            "grade": null
          },
          {
            "code": "CSE142",
            "name": "Digital Logic Design",
            "status": "now",
            "grade": null
          },
          {
            "code": "CSE241",
            "name": "Data Structures",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE242",
            "name": "Algorithms",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g3",
        "name": "Electives",
        "note": "From the elective lists.",
        "required": 18,
        "earned": 0,
        "inProgress": 0,
        "courses": [
          {
            "code": "CSE4xx",
            "name": "Machine Learning",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE4xx",
            "name": "Computer Vision",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE4xx",
            "name": "Cloud Computing",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g4",
        "name": "Graduation project",
        "note": "Two project courses.",
        "required": 6,
        "earned": 0,
        "inProgress": 0,
        "courses": [
          {
            "code": "CSE491",
            "name": "Graduation Project 1",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE492",
            "name": "Graduation Project 2",
            "status": "no",
            "grade": null
          }
        ]
      }
    ],
    "nextSteps": [
      {
        "title": "Register for Spring 2027",
        "text": "8 courses are open to you."
      },
      {
        "title": "Finish field training",
        "text": "Opens at 60 earned credit hours."
      },
      {
        "title": "Graduation project",
        "text": "6 credit hours. Not started yet."
      }
    ]
  },
  "ar": {
    "groups": [
      {
        "id": "g0",
        "name": "متطلبات الجامعة",
        "note": "إنسانيات ولغات.",
        "required": 12,
        "earned": 3,
        "inProgress": 2,
        "courses": [
          {
            "code": "HUM121",
            "name": "الكتابة الفنية",
            "status": "passed",
            "grade": "B+"
          },
          {
            "code": "HUM122",
            "name": "المجتمع والأخلاقيات",
            "status": "now",
            "grade": null
          },
          {
            "code": "HUM211",
            "name": "الاقتصاد الهندسي",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g1",
        "name": "متطلبات الكلية",
        "note": "رياضيات وعلوم وأساسيات الهندسة.",
        "required": 36,
        "earned": 6,
        "inProgress": 6,
        "courses": [
          {
            "code": "PHM111",
            "name": "التفاضل والتكامل ١",
            "status": "passed",
            "grade": "B"
          },
          {
            "code": "MEC111",
            "name": "الرسم الهندسي",
            "status": "passed",
            "grade": "C+"
          },
          {
            "code": "PHM112",
            "name": "التفاضل والتكامل ٢",
            "status": "now",
            "grade": null
          },
          {
            "code": "PHM121",
            "name": "الجبر الخطي",
            "status": "now",
            "grade": null
          },
          {
            "code": "PHM113",
            "name": "المعادلات التفاضلية",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g2",
        "name": "مواد التخصص الأساسية",
        "note": "مواد هندسة الحاسبات والذكاء الاصطناعي اللي الكل بياخدها.",
        "required": 72,
        "earned": 3,
        "inProgress": 6,
        "courses": [
          {
            "code": "CSE141",
            "name": "أساسيات الحوسبة",
            "status": "passed",
            "grade": "A-"
          },
          {
            "code": "CSE121",
            "name": "البرمجة الهيكلية",
            "status": "now",
            "grade": null
          },
          {
            "code": "CSE142",
            "name": "تصميم المنطق الرقمي",
            "status": "now",
            "grade": null
          },
          {
            "code": "CSE241",
            "name": "هياكل البيانات",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE242",
            "name": "الخوارزميات",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g3",
        "name": "المواد الاختيارية",
        "note": "من قوايم الاختياري.",
        "required": 18,
        "earned": 0,
        "inProgress": 0,
        "courses": [
          {
            "code": "CSE4xx",
            "name": "تعلّم الآلة",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE4xx",
            "name": "الرؤية بالحاسب",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE4xx",
            "name": "الحوسبة السحابية",
            "status": "no",
            "grade": null
          }
        ]
      },
      {
        "id": "g4",
        "name": "مشروع التخرج",
        "note": "مادتين مشروع.",
        "required": 6,
        "earned": 0,
        "inProgress": 0,
        "courses": [
          {
            "code": "CSE491",
            "name": "مشروع التخرج ١",
            "status": "no",
            "grade": null
          },
          {
            "code": "CSE492",
            "name": "مشروع التخرج ٢",
            "status": "no",
            "grade": null
          }
        ]
      }
    ],
    "nextSteps": [
      {
        "title": "سجّل لترم ربيع 2027",
        "text": "فيه 8 مواد متاحة لك."
      },
      {
        "title": "كمّل التدريب الميداني",
        "text": "بتفتح عند 60 ساعة معتمدة."
      },
      {
        "title": "مشروع التخرج",
        "text": "6 ساعات. لسه مبدأتش."
      }
    ]
  }
} as Record<'en' | 'ar', DegreeRequirements>;
