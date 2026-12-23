# Setup

Do Part 1 first. Part 2 needs an AWS account and takes the portal live.

## Part 1: Put the code on GitLab

1. Create an account at <https://gitlab.com>. GitLab may ask you to verify it before pipelines will run.
2. In a terminal, go to this folder and run the commands below. Replace `USERNAME` with your GitLab username.

   ```bash
   git init -b main
   git add .
   git commit -m "Build serverless admission portal"
   git remote add origin https://gitlab.com/USERNAME/admission-portal.git
   git push -u origin main
   ```

   The push creates the project for you, as private. If Git asks for a password, use a personal access
   token instead: in GitLab open **Preferences > Access tokens** and create one with `write_repository`.
3. In the project, open **Build > Pipelines**. The two test jobs should turn green. The plan and deploy
   jobs stay hidden until Part 2 is done.
4. When you want employers to see it: **Settings > General > Visibility**, then choose Public.

## Part 2: Put it live on AWS

These steps are for the newer AWS sign-up, where your work sits in a "project" and you sign in with an AWS
Builder ID. There is no root user and no Region menu.

### 1. Protect your account and check your Region

1. Open <https://settings.aws.com> and choose **Manage security and sign-in**.
2. On the **Security** page choose **Register device**, then **Authenticator app**, and follow the steps.
3. Back in AWS Settings choose **Project**, then **Overview > Additional Info**, and read the **Region**. AWS
   picks it from your country and it cannot be changed. This project uses `us-east-2` (Ohio), the one given
   to Canada and the United States. If yours is different, change the `region` default in
   `infra/variables.tf` and `bootstrap/main.tf`, then push.

You do not need to "activate advanced features". It cannot be undone.

The Terraform code also creates a budget that emails you near 5 USD a month.

### 2. Let GitLab deploy to AWS (one time)

1. Open the AWS console and choose **CloudShell** (the terminal icon at the top). It is already signed in as
   you, so no access keys are needed.
2. Choose **Actions > Upload file** and upload `bootstrap/main.tf`.
3. Run this, with your own GitLab username:

   ```bash
   mkdir -p ~/bootstrap && mv ~/main.tf ~/bootstrap/ && cd ~/bootstrap
   curl -sLo /tmp/tf.zip https://releases.hashicorp.com/terraform/1.17.3/terraform_1.17.3_linux_amd64.zip
   unzip -o /tmp/tf.zip terraform -d /tmp
   export TF_DATA_DIR=/tmp/tfdata
   /tmp/terraform init
   /tmp/terraform apply -var gitlab_project=USERNAME/admission-portal
   ```

4. Type `yes`, then copy the `aws_role_arn` it prints.

### 3. Add three variables in GitLab

Open **Settings > CI/CD > Variables** and add these. Set visibility to Visible and leave Protected ticked.

| Key | Value |
|---|---|
| `AWS_ROLE_ARN` | The value you just copied |
| `TF_VAR_sender_email` | An email address you own |
| `TF_VAR_alert_email` | Where alarms should go (it can be the same) |

### 4. Deploy

1. Open **Build > Pipelines > New pipeline** and run it on `main`.
2. When `plan` finishes, open its log and read what Terraform will create.
3. Press play on `deploy`. CloudFront makes the first run take several minutes. The website address is
   at the end of the log and under **Operate > Environments**.
4. AWS sends two emails. Click the link in both: one verifies your sender address, one turns on alarms.

### 5. Make yourself staff

1. Open the website and create an account.
2. In the AWS console open **Cognito > User pools > admission-portal-users > Users**, choose your user and
   add it to the `admins` group.
3. Sign out of the website and in again. The **Staff review** link appears.

New AWS accounts can only email verified addresses. Applicants using another address will not get emails
until you verify that address in SES or ask AWS for production access.

## If something goes wrong

| You see | Do this |
|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | The `gitlab_project` in step 2 must match your project path exactly, and the job must run on `main`. |
| `Your account must be verified before you can add new CloudFront resources` | New accounts sometimes need this. Open a free AWS Support case and ask for CloudFront access. |
| `explicit deny in a service control policy` | AWS does not allow that action on this type of account. If it mentions `budgets`, add the GitLab variable `TF_VAR_monthly_budget_usd` with the value `0` and run the pipeline again. If it mentions a Region, check step 1. |
| No status email | Check spam, then check that both sender and recipient are verified in SES. |
| "Something went wrong" on the website | Open CloudWatch > Log groups > `/aws/lambda/admission-portal-api`. |

## Remove everything

1. Empty the documents bucket in the S3 console, including old versions. Terraform refuses to delete a
   bucket with applicants' files in it.
2. In GitLab open **Operate > Terraform states**, choose **Copy Terraform init command**, and run it
   inside `infra/` on a computer that has Terraform and AWS access.
3. Copy `terraform.tfvars.example` to `terraform.tfvars`, fill it in, and run `terraform destroy`.
