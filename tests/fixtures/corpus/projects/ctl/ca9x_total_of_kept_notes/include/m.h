#ifndef M_H
#define M_H
struct m_note { int value; struct m_note *next; };
typedef int (*m_visit)(int);
/* what the visitor returns for the count, and the count that is noted meanwhile */
int m_total(m_visit visit, int count);
#endif
