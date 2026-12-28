#ifndef M_H
#define M_H
enum { M_COMMANDS = 4 };
typedef int (*m_command)(int);
int m_report(unsigned kind, int value);
/* the result of the command, 0 for an unknown one */
int m_run(unsigned command, int value);
#endif
