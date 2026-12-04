import { type ReactNode } from 'react';
import { ExternalLink } from 'lucide-react';
import { CommandList } from '../components/CommandList';
import './setup-guide.css';

export const GUIDE_STEPS = [
  ['prepare', 'Chuẩn bị công cụ'], ['source', 'Lấy mã nguồn'], ['python', 'Cài thư viện'],
  ['first-run', 'Cho phép chạy lệnh npm'], ['firewall', 'Cho phép kết nối LAN'], ['phone', 'Cài ứng dụng trên điện thoại'],
] as const;

function Link({ href, children }: { href: string; children: ReactNode }) {
  return <a href={href} target="_blank" rel="noreferrer">{children}<ExternalLink size={12} aria-hidden="true" /></a>;
}

function Step({ id, children }: { id: typeof GUIDE_STEPS[number][0]; children: ReactNode }) {
  const index = GUIDE_STEPS.findIndex(step => step[0] === id);
  return <section className="guide-step" id={`guide-${id}`} aria-labelledby={`guide-title-${id}`}>
    <h2 id={`guide-title-${id}`} tabIndex={-1}><span>{String(index + 1).padStart(2, '0')}</span>{GUIDE_STEPS[index][1]}</h2>
    <div className="guide-step-body">{children}</div>
  </section>;
}

const installCommands = ['Git.Git', 'OpenJS.NodeJS.22', 'Python.Python.3.12', 'Docker.DockerDesktop', 'Microsoft.VisualStudioCode']
  .map(id => `winget install --exact --id ${id} --source winget`);

// Only shown for manual execution. Scope stays on the selected LAN interface/subnet.
const lanCommands = [
  `$asdLanIp = (Select-String -Path .\\ai\\edge_firmware\\include\\network_config.h -Pattern '^\\s*#define\\s+MQTT_BROKER_HOST\\s+"([^"]+)"').Matches.Groups[1].Value`,
  '$asdLanInterface = (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $asdLanIp -ErrorAction Stop).InterfaceAlias',
  "$asdLanScope = @{ Direction='Inbound'; Action='Allow'; Enabled='True'; Profile='Any'; InterfaceAlias=$asdLanInterface; RemoteAddress='LocalSubnet'; ErrorAction='Stop' }",
  ...[
    { name: 'ASD-EASE-Guide-TCP', protocol: 'TCP', ports: '1883,8003,8443,8444', addresses: '$asdLanIp' },
    { name: 'ASD-EASE-Guide-mDNS', protocol: 'UDP', ports: '5353', addresses: "$asdLanIp,'224.0.0.251'" },
  ].map(rule => `if (Get-NetFirewallRule -Name '${rule.name}' -ErrorAction SilentlyContinue) {\n  Set-NetFirewallRule -Name '${rule.name}' @asdLanScope -Protocol ${rule.protocol} -LocalPort ${rule.ports} -LocalAddress ${rule.addresses}\n} else {\n  New-NetFirewallRule -Name '${rule.name}' -DisplayName '${rule.name}' @asdLanScope -Protocol ${rule.protocol} -LocalPort ${rule.ports} -LocalAddress ${rule.addresses}\n}`),
];

export function SetupGuide() {
  return <div className="setup-guide">
    <header className="guide-heading"><h1>Hướng dẫn cài đặt và sử dụng</h1>
      <a href="/huong-dan.html" download="ASD-EASE-huong-dan.html" className="guide-download">Tải bản hướng dẫn để mở khi chưa cài đặt</a></header>
      <div className="guide-sections">
        <Step id="prepare">
          <p>Windows 11 có Internet. PowerShell: chạy lệnh cài công cụ còn thiếu.</p>
          <details><summary>Nếu thiếu WinGet — PowerShell quản trị</summary>
            <CommandList commands={[
              'Install-PackageProvider -Name NuGet -Force | Out-Null',
              'Install-Module -Name Microsoft.WinGet.Client -Repository PSGallery -Scope CurrentUser -Force',
              'Import-Module Microsoft.WinGet.Client',
              'Repair-WinGetPackageManager -AllUsers',
            ]} label="Cài WinGet" />
          </details>
          <details><summary>Cài WSL cho Docker — PowerShell quản trị</summary>
            <CommandList commands={['wsl --install --no-distribution', 'wsl --update']} label="Cài WSL" />
            <p>Khởi động lại Windows nếu được yêu cầu.</p>
          </details>
          <div className="guide-installs"><CommandList commands={installCommands} label="Cài công cụ" /></div>
          <p>Cài xong: mở lại VS Code, mở Docker Desktop, dùng WSL 2 / Linux containers và chờ Engine running. Nếu báo tắt ảo hóa, bật Virtualization trong BIOS/UEFI.</p>
        </Step>

        <Step id="source">
          <p>Chủ repo mời tài khoản GitHub làm collaborator và push bản bàn giao lên dev. Người nhận chấp nhận lời mời, mở PowerShell tại nơi muốn lưu dự án rồi chạy:</p>
          <CommandList commands={[
            'git clone --branch dev https://github.com/namtrungdn310/ASD-EASE.git',
            'cd ASD-EASE',
            'code .',
          ]} label="Lấy mã nguồn" />
          <p>Đăng nhập GitHub khi Git yêu cầu. Sau khi clone, tiếp tục cài thư viện bên dưới.</p>
        </Step>

        <Step id="python">
          <p>Terminal → New Terminal → PowerShell, tại root ASD-EASE. Đã có .venv thì bỏ lệnh đầu.</p>
          <CommandList commands={[
            'py -3.12 -m venv .venv',
            '.\\.venv\\Scripts\\python.exe -m pip install --upgrade pip',
            '.\\.venv\\Scripts\\python.exe -m pip install -r backend/requirements.txt',
            '.\\.venv\\Scripts\\python.exe -m pip install -r scripts/requirements-local.txt',
            '.\\.venv\\Scripts\\python.exe -m pip install platformio==6.2.0 pyserial',
          ]} label="Cài thư viện Python và PlatformIO" />
          <p>Không cần kích hoạt .venv. npm run dev tự cài thư viện frontend; không cần tải dataset hoặc train lại model.</p>
        </Step>

        <Step id="first-run">
          <p>Chỉ khi báo npm.ps1 bị chặn. Chạy một lần cho tài khoản Windows; chọn Y nếu được hỏi:</p>
          <CommandList commands={['Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned']} label="Cho phép chạy npm.ps1" />
        </Step>

        <Step id="firewall">
          <p>Đã kết nối được thì bỏ qua. Nếu LAN bị tường lửa chặn, mở PowerShell quản trị tại root ASD-EASE:</p>
          <details><summary>Cho phép các cổng LAN mặc định</summary>
            <p>Chạy lần lượt, gặp lỗi thì dừng. IP lấy từ network_config.h; chỉ cho phép card mạng đó và thiết bị cùng subnet. Chạy lại khi đổi IP.</p>
            <CommandList commands={lanCommands} label="Cho phép kết nối LAN khi bị chặn" />
          </details>
          <p>Nếu dùng cổng khác mặc định, sửa số cổng trong lệnh. Wi-Fi có trang đăng nhập hoặc chặn thiết bị liên lạc với nhau: dùng hotspot; lệnh tường lửa không gỡ được chặn của router.</p>
          <details><summary>Nếu điện thoại chưa mở được HTTPS</summary>
            <CommandList commands={['npm.cmd run pwa:doctor']} />
          </details>
        </Step>

        <Step id="phone">
          <p>Thực hiện sau khi khung <strong>Điện thoại</strong> trên laptop báo đã thiết lập HTTPS/PWA. Giữ npm run dev đang chạy; điện thoại và laptop cùng Wi-Fi/hotspot.</p>
          <p>Trong terminal của laptop, lấy hai địa chỉ sau rồi gửi sang điện thoại:</p>
          <ul>
            <li><strong>CA cho iPhone:</strong> địa chỉ bắt đầu bằng http:// và kết thúc bằng :8444/ca.cer — tải chứng chỉ cho cả iPhone và Android.</li>
            <li><strong>PWA điện thoại:</strong> địa chỉ bắt đầu bằng https://, kết thúc bằng /#teacher — mở để cài ứng dụng. Dùng nguyên địa chỉ terminal in ra; không dùng localhost:5173 trên điện thoại.</li>
          </ul>
          <details open><summary>iPhone</summary><ol>
            <li>Mở <strong>Safari</strong>, dán địa chỉ ở dòng <strong>CA cho iPhone</strong> vào thanh địa chỉ → Đi → <strong>Cho phép</strong> tải hồ sơ → Đóng.</li>
            <li>Rời Safari, mở ứng dụng <strong>Cài đặt</strong> trên iPhone → <strong>Đã tải về hồ sơ</strong>. Nếu không thấy, vào <strong>Cài đặt chung → VPN & Quản lý thiết bị</strong>.</li>
            <li>Chọn hồ sơ <strong>ASD-EASE Local CA - tên laptop</strong> đúng máy đang dùng → <strong>Cài đặt</strong> → nhập mật mã mở khóa iPhone → xác nhận <strong>Cài đặt</strong> → Xong.</li>
            <li>Vào <strong>Cài đặt → Cài đặt chung → Giới thiệu → Cài đặt tin cậy chứng nhận</strong>. Bật công tắc của đúng <strong>ASD-EASE Local CA - tên laptop</strong> trong phần tin cậy hoàn toàn → <strong>Tiếp tục</strong> nếu được hỏi.</li>
            <li>Quay lại Safari, mở nguyên địa chỉ ở dòng <strong>PWA điện thoại</strong>. Chỉ tiếp tục khi trang ASD-EASE mở được <strong>không còn cảnh báo chứng chỉ</strong>.</li>
            <li>Bấm <strong>Chia sẻ</strong> (ô vuông có mũi tên đi lên) → <strong>Thêm vào Màn hình chính</strong>. Nếu chưa thấy mục này, kéo danh sách xuống hoặc chọn <strong>Sửa tác vụ</strong>. Bật <strong>Mở dưới dạng ứng dụng web</strong> nếu có → <strong>Thêm</strong>.</li>
            <li>Về Màn hình chính, bấm biểu tượng <strong>ASD-EASE</strong>. Ứng dụng phải mở riêng, không có thanh địa chỉ Safari; hiện màn hình ghép nối là bình thường nếu chưa ghép.</li>
          </ol>
          <p>Không thấy hồ sơ sau khi tải quá 8 phút: tải lại ca.cer rồi cài ngay. Đã cài hồ sơ vẫn cần bật tin cậy ở bước 4.</p>
          <p>Đối chiếu: <Link href="https://support.apple.com/vi-vn/102400">cài hồ sơ</Link>, <Link href="https://support.apple.com/vi-vn/102390">tin cậy chứng chỉ</Link>, <Link href="https://support.apple.com/en-az/guide/iphone/iphea86e5236/26/ios/26">cài ứng dụng web</Link>.</p></details>
          <details><summary>Android</summary><ol>
            <li>Mở <strong>Chrome</strong>, dán địa chỉ ở dòng <strong>CA cho iPhone</strong> vào thanh địa chỉ; tải file <strong>ca.cer</strong>, thường nằm trong thư mục <strong>Tải xuống / Downloads</strong>.</li>
            <li>Mở <strong>Cài đặt</strong> trên điện thoại. Tìm <strong>Cài đặt chứng chỉ</strong> hoặc <strong>Chứng chỉ CA</strong>. Đường dẫn thường là <strong>Bảo mật và quyền riêng tư → Cài đặt bảo mật khác → Mã hóa và thông tin xác thực → Cài đặt chứng chỉ → Chứng chỉ CA</strong>; tên mục tùy hãng và phiên bản.</li>
            <li>Chọn cài <strong>Chứng chỉ CA</strong>, xác nhận cảnh báo chỉ khi đúng chứng chỉ laptop của bạn → nhập mã khóa điện thoại nếu được hỏi → <strong>Tải xuống → ca.cer</strong>. Không chọn loại chứng chỉ Wi-Fi hoặc VPN/người dùng thay cho CA.</li>
            <li>Quay lại Chrome, mở nguyên địa chỉ ở dòng <strong>PWA điện thoại</strong>. Trang ASD-EASE phải mở được <strong>không còn cảnh báo chứng chỉ</strong>; Android không có bước bật công tắc tin cậy như iPhone.</li>
            <li>Bấm menu <strong>⋮ → Cài đặt và tạo lối tắt → Cài đặt</strong>. Chrome phiên bản khác có thể ghi <strong>Cài đặt ứng dụng</strong> hoặc <strong>Thêm vào màn hình chính</strong>; chọn cài ứng dụng nếu có, rồi xác nhận.</li>
            <li>Mở biểu tượng <strong>ASD-EASE</strong>, kiểm tra ứng dụng mở riêng, không có thanh địa chỉ Chrome. Nếu chỉ mở lại tab Chrome thì đó là lối tắt, chưa xác nhận đã cài PWA.</li>
          </ol><p>Nếu không có mục Chứng chỉ CA hoặc máy bị chặn cài, cần kiểm tra theo đúng hãng/phiên bản Android; không bỏ qua lỗi chứng chỉ để cài tiếp.</p>
          <p>Đối chiếu: <Link href="https://support.google.com/pixelphone/answer/2844832?hl=vi">quản lý chứng chỉ</Link>, <Link href="https://support.google.com/chrome/answer/9658361?co=GENIE.Platform%3DAndroid&hl=vi">cài ứng dụng bằng Chrome</Link>.</p></details>
          <p>Chỉ cần cài và tin cậy CA một lần cho mỗi cặp laptop–điện thoại, miễn CA không bị thay hoặc hết hạn. Cài được ứng dụng chưa đồng nghĩa đã ghép thiết bị hay bật thông báo; phần này chỉ hướng dẫn cài đặt.</p>
        </Step>

      </div>
  </div>;
}
