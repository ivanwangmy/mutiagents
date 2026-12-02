import { PasswordForm } from '../components/account/PasswordForm'
import { AuthLayout } from '../components/workspace/AuthLayout'

export function PasswordGatePage() {
  return (
    <AuthLayout
      title="请修改初始密码"
      description="首次登录必须修改初始密码，完成后其他功能才会开放"
    >
      <PasswordForm submitLabel="修改并重新登录" />
    </AuthLayout>
  )
}
