#include "w.h"
int main(void) { struct job job = {IDLE, 0}; job_step(&job, 1); return job.stage == RUNNING ? 0 : 1; }
